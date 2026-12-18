"""文件功能：将临时加密包绑定管理员登录会话，限制下载时长并延迟回收在途文件。"""

import logging
import re
from datetime import timedelta

from fastapi.responses import FileResponse

from app.core.config import get_settings
from app.core.exceptions import AppException
from app.core.time_utils import utc_now
from app.db.profile import resolve_deployment_profile

from .archive import export_archive
from .crypto import BackupError
from .lite import volume
from .vault import Vault


class Exports:
    """仅在当前单进程保留授权，任务日志中的 ID 不能独立用于下载。"""

    def __init__(self):
        self.owners = {}
        self.readers = {}
        self.paths = {}

    def build(self, vault, item, progress, settings):
        """在关联业务卷的非公开目录暂存加密包。"""
        job = progress.job
        root = (volume() or settings.page_screenshot_local_root_path) / ".wp-exports"
        if root.is_symlink():
            raise BackupError("导出暂存目录不安全。")
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
        path = root / (job.id + ".zip")
        export_archive(vault, item, path, progress)
        job.archive_bytes = path.stat().st_size
        job.download_until = utc_now() + timedelta(hours=1)
        self.paths[job.id] = (path, job.download_until, item.id)

    def clean(self, initial=False):
        """重启清除无主缓存。到期或已删除的恢复点不再接受下载。"""
        if resolve_deployment_profile(get_settings()).multi_process_requested:
            return
        root = (volume() or get_settings().page_screenshot_local_root_path) / ".wp-exports"
        if initial and root.is_dir() and not root.is_symlink():
            for path in root.iterdir():
                if (
                    path.stem not in self.paths
                    and path.is_file()
                    and (re.fullmatch(r"[0-9a-f]{32}\.zip", path.name) or path.name.startswith(".writing-"))
                ):
                    path.unlink(missing_ok=True)
        for key, (path, expires, _) in list(self.paths.items()):
            if expires <= utc_now() and not self.readers.get(key):
                path.unlink(missing_ok=True)
                self.paths.pop(key, None)
                self.owners.pop(key, None)

    def response(self, key: str, owner: str):
        """每次下载或 Range 重试均复核来源，传输期间固定文件生命周期。"""
        if self.owners.get(key) != owner or key not in self.paths:
            raise AppException(410, "BACKUP_EXPIRED", "下载已失效，请重新生成。")
        path, expires, sid = self.paths[key]
        vault = Vault.configured(get_settings())
        if utc_now() >= expires or not path.is_file() or not (vault.snapshots / f"{sid}.meta").is_file():
            raise AppException(410, "BACKUP_EXPIRED", "备份已删除或下载已过期。")
        readers = self.readers
        readers[key] = readers.get(key, 0) + 1

        class Download(FileResponse):
            """客户端断线也释放读取计数。"""

            async def __call__(self, scope, receive, send):
                try:
                    await super().__call__(scope, receive, send)
                finally:
                    readers[key] -= 1
                    if not readers[key]:
                        readers.pop(key)

        logging.getLogger(__name__).info("管理员下载加密备份 %s", key)
        return Download(
            path,
            filename=f"wp-backup-{sid}.zip",
            media_type="application/zip",
            headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
        )
