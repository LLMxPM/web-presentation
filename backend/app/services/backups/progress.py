"""文件功能：在专用线程汇总备份阶段、速度、预计剩余时间与协作取消信号。"""

import time
from threading import Event
from uuid import uuid4

from app.core.time_utils import utc_now
from app.schemas.backup import BackupJob

from .crypto import Cancelled


class Progress:
    """大文件按块更新计数，不按块写数据库或任务日志。"""

    def __init__(self, action, sid, operator):
        self.cancel = Event()
        self.job = BackupJob(
            id=uuid4().hex, action=action, snapshot_id=sid, operator=operator, started_at=utc_now()
        )
        self.begin("准备中")

    def begin(self, phase: str, total=0, size=0) -> None:
        """各阶段分别统计，避免重复读取造成进度超过百分百。"""
        self.start = time.monotonic()
        self.size = size
        self.job.phase = phase
        self.job.total = total
        self.job.completed = self.job.processed_bytes = self.job.bytes_per_second = 0
        self.job.remaining_seconds = None

    def check(self) -> None:
        """发布及清理前可安全退出，已发布的恢复点不会被撤销。"""
        if self.cancel.is_set():
            raise Cancelled("已取消操作。")

    def advance(self, chunk: bytes) -> None:
        """计算当前阶段平均处理速率。"""
        self.check()
        self.job.processed_bytes += len(chunk)
        speed = int(self.job.processed_bytes / max(time.monotonic() - self.start, 0.1))
        self.job.bytes_per_second = speed
        if speed and self.size:
            self.job.remaining_seconds = max(0, self.size - self.job.processed_bytes) // speed

    def done(self) -> None:
        """完成一个对象或数据库文件。"""
        self.job.completed += 1
