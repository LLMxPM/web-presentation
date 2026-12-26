"""文件功能：串行管理管理员分片上传、预检、恢复执行、过期回收和 Lite 切换。"""

import asyncio
import hashlib
import logging
from datetime import timedelta
from uuid import uuid4
from zipfile import BadZipFile

from app.core.config import get_settings
from app.core.exceptions import AppException
from app.core.time_utils import utc_now
from app.db.backup import SnapshotError
from app.db.profile import resolve_deployment_profile
from app.schemas.restore import RestoreStatus

from . import lite
from .archive import MAX_PACKAGE
from .crypto import BackupError, Cancelled
from .progress import Progress
from .restore import RestorePlan, clean_abandoned

logger = logging.getLogger(__name__)
TERMINAL = {"failed", "cancelled"}


def deadline():
    """空闲一小时失效，每次成功上传和阶段完成重新计时。"""
    return utc_now() + timedelta(hours=1)


class RestoreSessions:
    """单实例同时只保留一份待确认副本，长操作由独立线程执行。"""

    def __init__(self, manager):
        self.manager = manager
        self.status = None
        self.worker = None
        self.progress = None
        self.owner = None
        self.plan = None
        self.initialized = False

    async def initialize(self):
        """只在单进程启动或首个请求时回收一次，由管理锁串行调用。"""
        settings = get_settings()
        if not self.initialized and not resolve_deployment_profile(settings).multi_process_requested:
            root = lite.volume() or settings.page_screenshot_local_root_path
            await asyncio.to_thread(clean_abandoned, root)
            self.initialized = True

    def lookup(self, owner, identity):
        """恢复会话只归发起该操作的管理员登录态所有。"""
        status = self.status
        if not status or identity != status.id or self.owner != owner:
            raise AppException(410, "RESTORE_EXPIRED", "恢复会话已结束，请重新选择备份。")
        if not self.worker and status.expires_at <= utc_now():
            raise AppException(410, "RESTORE_EXPIRED", "恢复会话已过期，请重新预检。")
        return status

    def active_id(self, owner):
        """同一登录在新标签页也能找回任务，其他会话不可见。"""
        if (
            self.owner == owner
            and self.status
            and self.status.state not in TERMINAL
            and (self.worker or self.status.expires_at > utc_now())
        ):
            return self.status.id
        return None

    def view(self, owner, identity):
        """复制线程进度，不公开源路径、连接配置或密钥。"""
        status = self.lookup(owner, identity).model_copy()
        if self.worker:
            job = self.progress.job
            status.phase, status.total, status.completed = job.phase, job.total, job.completed
        return status

    async def reap(self):
        """在管理锁内清理过期会话，不动已交接副本。"""
        if (
            self.status
            and not self.worker
            and self.status.state != "activating"
            and self.status.expires_at <= utc_now()
        ):
            await asyncio.to_thread(self.plan.discard)
            self.status = self.plan = None

    async def begin(self, source, owner, operator):
        """先检查容量和部署再对外发放编号。"""
        settings = get_settings()
        if resolve_deployment_profile(settings).multi_process_requested:
            raise BackupError("仅单进程部署支持恢复。")
        size = source.size or 0
        if size > MAX_PACKAGE:
            raise AppException(413, "RESTORE_TOO_LARGE", "单包上限为 512 GiB。")
        async with self.manager.guard:
            self.manager.ensure_idle()
            await self.initialize()
            await self.reap()
            if self.status and self.status.state not in TERMINAL:
                raise BackupError("已有待处理的恢复会话，请先完成或取消。")
            identity = uuid4().hex
            plan = RestorePlan(settings, source, identity)
            try:
                await asyncio.to_thread(plan.prepare, size)
            except Exception:
                if (plan.work / ".restore-session").is_file() and not plan.work.parent.is_symlink():
                    await asyncio.to_thread(plan.discard, False)
                raise
            self.plan, self.owner, self.operator = plan, owner, operator
            self.status = RestoreStatus(
                id=identity,
                size=size,
                state="uploading" if size else "selected",
                expires_at=deadline(),
                can_activate=lite.supported(settings),
            )
            logger.info("管理员 %s 创建恢复会话 %s", operator, identity)
            return self.status.model_copy()

    async def upload(self, owner, identity, number, content, digest):
        """只允许顺序追加，已接收的分片必须与重试内容完全一致。"""
        async with self.manager.guard:
            status = self.lookup(owner, identity)
            offset = number * status.part_size
            if (
                status.state != "uploading"
                or number < 0
                or offset > status.received
                or len(content) != min(status.part_size, status.size - offset)
                or not content
            ):
                raise BackupError("上传位置或分片大小不符，请刷新进度。")

            def write():
                """HTTP 页面没有 Web Crypto 时仍校验重试字节及整包认证。"""
                if digest and hashlib.sha256(content).hexdigest() != digest:
                    raise BackupError("分片校验失败。")
                with self.plan.package.open("a+b") as f:
                    if offset < status.received:
                        f.seek(offset)
                        if f.read(len(content)) != content:
                            raise BackupError("重传分片与已接收内容不一致。")
                    else:
                        f.truncate(offset)
                        f.write(content)

            await asyncio.to_thread(write)
            status.received = max(status.received, offset + len(content))
            status.expires_at = deadline()
            return status.model_copy()

    async def advance(self, owner, identity, action, confirmation="", secret=None, *, use_historical=False):
        """分步确认，重复提交只返回已受理的操作。"""
        async with self.manager.guard:
            status = self.lookup(owner, identity)
            if action == "cancel":
                if status.state == "activating":
                    raise BackupError("切换期间不能取消。")
                if self.worker:
                    self.progress.cancel.set()
                else:
                    await asyncio.to_thread(self.plan.discard)
                    status.state = "cancelled"
                return status.model_copy()
            if action != "checking" and (not confirmation or confirmation != status.confirmation):
                raise BackupError("预检确认已失效。")
            if status.state == action or (action == "restoring" and status.state == "ready"):
                return status.model_copy()
            self.manager.ensure_idle()
            expected = {"checking": {"selected", "uploading"}, "restoring": {"checked"}, "activating": {"ready"}}
            if status.state not in expected[action] or status.received != status.size:
                raise BackupError("请完成上传并按顺序操作。")
            if action == "activating" and not status.can_activate:
                raise BackupError("此部署仅支持恢复到新目录，请按离线指南切换。")
            if action == "restoring":
                if use_historical and not self.plan.historical:
                    raise BackupError("没有可接管的原对象目录，请重新预检。")
                self.plan.use_historical = status.use_historical = use_historical
            status.state = action
            self.progress = Progress("verify", identity, self.operator)
            self.worker = asyncio.create_task(self.run(action, secret))
            return status.model_copy()

    async def run(self, action, secret):
        """后台任务不依赖浏览器连接；对外仅返回可公开的失败原因。"""
        status = self.status
        logger.info("管理员 %s 执行恢复 %s %s", self.operator, status.id, action)
        try:
            if action == "checking":
                await asyncio.to_thread(self.plan.check, secret, status, self.progress)
                self.progress.check()
                status.confirmation = uuid4().hex
                status.state = "checked"
            elif action == "restoring":
                await asyncio.to_thread(self.plan.execute, self.progress)
                self.progress.check()
                status.state = "ready"
            elif action == "activating":
                await asyncio.to_thread(self.activate)
            else:
                raise BackupError("未知恢复操作。")
        except Exception as exc:  # noqa: BLE001 - 上传文件、数据库与目录错误不能回显敏感信息
            status.state = "cancelled" if isinstance(exc, Cancelled) else "failed"
            status.message = "恢复失败，请检查备份、可用空间和目标权限。"
            if isinstance(exc, (SnapshotError, BackupError)):
                status.message = str(exc)
            elif isinstance(exc, BadZipFile):
                status.message = "备份包损坏或格式不正确。"
            logger.warning("恢复 %s 失败 %s", status.id, type(exc).__name__)
            try:
                await asyncio.to_thread(self.plan.discard)
            except OSError:
                logger.error("无法清理恢复暂存 %s", status.id)
        finally:
            status.expires_at = deadline()
            self.worker = None

    def activate(self):
        """维持停写直到 Lite 入口关闭本进程；失败时恢复写入。"""
        window = self.manager.window
        self.progress.begin("等待业务排空，准备切换")
        settings = get_settings()
        with window.pause(settings.database_url, self.progress.check):
            if settings is not self.plan.settings:
                raise BackupError("预检后系统配置发生变化，请重新预检。")
            lightweight = self.status.snapshot.mode == "lightweight"
            if lightweight and not self.plan.use_historical:
                from app.db.backup_binding import inherit_storage
                inherit_storage(settings.database_url, self.plan.target / "web_presentation.db")
            try:
                lite.request_activation(settings, self.status.id, lightweight=lightweight)
            finally:
                # 主指针可能已经替换而备份指针或目录刷盘失败。此时不能恢复旧库写入。
                window.switching = True
                root = lite.volume()
                if not root or self.status.id not in lite.state(root).values():
                    window.switching = False

    async def shutdown(self):
        """停机时保留已交接数据，其余临时资料由本进程清理。"""
        if self.worker:
            self.progress.cancel.set()
            await self.worker
        if self.plan and self.status.state != "activating":
            await asyncio.to_thread(self.plan.discard)
