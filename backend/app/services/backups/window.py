"""文件功能：跟踪单进程业务写请求，备份时阻止新写入并等待在途任务排空。"""

import asyncio
import threading
import time
from contextlib import asynccontextmanager, contextmanager

from fastapi.responses import JSONResponse

from app.db.backup import busy

from .crypto import BackupError
from .lite import trial_pending


class WriteWindow:
    """事件循环接纳请求，独立备份线程进入维护期，锁仅保护计数。"""

    def __init__(self):
        self.lock = threading.Lock()
        self.active = 0
        self.closed = False
        self.switching = False

    async def middleware(self, request, call_next):
        """维护期保留管理员备份操作、读请求及 Worker 回执通道。"""
        path = request.url.path
        if path not in {"/readyz", "/healthz"} and trial_pending():
            return JSONResponse({"detail": "正在验证恢复副本。"}, status_code=503)
        if (
            request.method in {"GET", "HEAD", "OPTIONS"}
            or not path.startswith("/api/")
            or path.startswith("/api/admin/backups/")
        ):
            return await call_next(request)
        with self.lock:
            if self.closed:
                return JSONResponse(
                    {"code": "BACKUP_IN_PROGRESS", "detail": "正在生成备份，稍后可继续保存。"},
                    status_code=503,
                    headers={"Retry-After": "5"},
                )
            self.active += 1
        try:
            return await call_next(request)
        finally:
            with self.lock:
                self.active -= 1

    @asynccontextmanager
    async def drain(self, url: str):
        """热切换存储时拒绝新写入，异步等候在途请求和后台任务结束。"""
        with self.lock:
            if self.closed or self.switching:
                raise BackupError("正在进行其他维护。")
            self.closed = True
        try:
            deadline = time.monotonic() + 90
            while self.active or await asyncio.to_thread(busy, url):
                if time.monotonic() >= deadline:
                    raise BackupError("未能排空业务写入，请在空闲时重试。")
                await asyncio.sleep(0.25)
            yield
        finally:
            with self.lock:
                self.closed = self.switching

    @contextmanager
    def pause(self, url: str, check):
        """只在无业务写请求和待运行任务时放行，超时、失败、取消均解除维护。"""
        with self.lock:
            self.closed = True
        try:
            deadline = time.monotonic() + 90
            while self.active or busy(url):
                check()
                if time.monotonic() > deadline:
                    raise BackupError("90 秒内未排空业务任务，已恢复写入，请在空闲时重试。")
                time.sleep(0.5)
            check()
            yield
        finally:
            with self.lock:
                self.closed = self.switching
