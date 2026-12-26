"""文件功能：单进程调度手动与自动备份、互斥校验和回收，并持久化任务记录。"""

import asyncio
import logging
import time
from datetime import datetime, timedelta
from uuid import uuid4
from zoneinfo import ZoneInfo

from app.core.config import get_settings
from app.core.time_utils import utc_now
from app.db.backup import SnapshotError, check_dump_client
from app.schemas.backup import (
    BackupActivation,
    BackupJob,
    BackupMode,
    BackupOverview,
    BackupPolicy,
)

from .crypto import BackupError, Cancelled
from .engine import compatible, create, validate
from .exports import Exports
from .progress import Progress
from .sessions import RestoreSessions
from .setup import export_pending_key, prepare
from .vault import SetupError, Vault, expired
from .window import WriteWindow

logger = logging.getLogger(__name__)


def schedule(vault: Vault, now: datetime) -> datetime | None:
    """按当地日期去重，进程中断后允许补当天一次，调度关闭时不执行。"""
    policy = vault.policy()
    if not policy.enabled:
        return None
    hour, minute = map(int, policy.time.split(":"))
    today = now.replace(hour=hour, minute=minute, second=0, microsecond=0, fold=0)
    if (vault.root / "scheduled").exists() and vault.read("scheduled") == today.date().isoformat():
        return today + timedelta(days=1)
    return today


def logbook(vault: Vault) -> list[BackupJob]:
    """进程重启没有保活任务，旧的运行中记录按中断标记。"""
    records = []
    if (vault.root / "jobs").exists():
        for value in vault.read("jobs"):
            job = BackupJob.model_validate(value)
            if job.status == "running":
                job.status = "failed"
                job.message = "上次任务中断，请核对恢复点后重试。"
            records.append(job)
    return records


def record(vault: Vault, job: BackupJob) -> None:
    """界面保留最近 50 条，服务日志独立记录操作。"""
    previous = [row.model_dump(mode="json") for row in logbook(vault) if row.id != job.id]
    vault.write("jobs", [job.model_dump(mode="json"), *previous[:49]])


def commit_policy(vault: Vault, policy: BackupPolicy) -> None:
    """在仓库锁内提交策略，启用时只安排未来时间点。"""
    old = vault.policy()
    if policy.enabled and (not old.enabled or old.time != policy.time):
        now = utc_now().astimezone(ZoneInfo(get_settings().app_timezone))
        if now.strftime("%H:%M") >= policy.time:
            vault.write("scheduled", now.date().isoformat())
    vault.write("policy", policy.model_dump())


class BackupManager:
    """控制面只在主事件循环分配任务，长耗时 IO 固定在独立线程。"""

    def __init__(self):
        self.window = WriteWindow()
        self.exports = Exports()
        self.current: Progress | None = None
        self.worker: asyncio.Task | None = None
        self.guard = asyncio.Lock()
        self.restores = RestoreSessions(self)
        self.usage = (0.0, 0, 0)
        self.last: BackupJob | None = None

    def overview(self) -> BackupOverview:
        """活跃任务从内存读取进度，目录大小短期缓存避免反复扫描 NAS。"""
        zone = get_settings().app_timezone
        try:
            vault = Vault.configured(get_settings(), allow_setup=True)
            setup_id = vault.setup_id
            if time.monotonic() >= self.usage[0]:
                self.usage = (time.monotonic() + 60, *vault.usage())
            jobs = logbook(vault)
            # 线程写完终态并归还文件锁之前，不能向轮询方宣告下一项可执行。
            current = self.current
            active = (
                current.job.model_copy(update={"status": "running", "finished_at": None}) if current else self.last
            )
            if active:
                jobs = [active, *(item for item in jobs if item.id != active.id)]
            try:
                snapshots = vault.history()
            except FileNotFoundError:
                # 删除任务可能在列目录后移除清单。仅概览重读一次，持续缺失仍须报错。
                snapshots = vault.history()
            return BackupOverview(
                available=not setup_id,
                state="key_pending" if setup_id else "ready",
                setup_id=setup_id,
                timezone=zone,
                directory=str(vault.root),
                used_bytes=self.usage[1],
                free_bytes=self.usage[2],
                policy=vault.policy(),
                snapshots=snapshots,
                jobs=jobs,
                maintenance=self.window.closed,
                next_run=schedule(vault, utc_now().astimezone(ZoneInfo(zone))),
            )
        except BackupError as exc:
            state = exc.state if isinstance(exc, SetupError) else "storage_unavailable"
            return BackupOverview(available=False, state=state, timezone=zone, notice=str(exc))
        except (OSError, ValueError, KeyError, TypeError):
            return BackupOverview(
                available=False, state="storage_unavailable", timezone=zone, notice="无法读取备份仓库，请检查目录权限、挂载和清单。"
            )

    async def setup(self, initialize: bool, operator: str) -> BackupOverview:
        """主动检测才试写，不让概览轮询产生文件或初始化密钥。"""
        async with self.guard:
            self.ensure_idle()
            settings = get_settings()
            free = await asyncio.to_thread(prepare, settings, initialize)
            try:
                client = "" if initialize else await asyncio.to_thread(check_dump_client, settings.database_url)
            except SnapshotError as exc:
                raise BackupError(str(exc)) from exc
            self.usage = (0.0, 0, 0)
            result = await asyncio.to_thread(self.overview)
            result.free_bytes = free
            if client and result.state in {"ready", "key_pending", "not_initialized"}:
                result.notice = client
            if initialize:
                logger.info("管理员 %s 初始化备份仓库", operator)
            return result

    async def download_key(self, operator: str) -> bytes:
        """导出与首次任务互斥，审计不记录密码或文件内容。"""
        async with self.guard:
            self.ensure_idle()
            content = await asyncio.to_thread(export_pending_key, get_settings())
            logger.info("管理员 %s 下载首次备份恢复密钥", operator)
            return content

    async def save(self, policy: BackupPolicy, operator: str):
        """手动开启计划只影响未来时间点，避免保存后立即进入维护。"""

        def write():
            vault = Vault.configured(get_settings())
            with vault.exclusive(initialize=True):
                commit_policy(vault, policy)

        async with self.guard:
            self.ensure_idle()
            await asyncio.to_thread(write)
            logger.info("管理员 %s 修改备份策略 %s", operator, policy.model_dump())
        return policy

    def ensure_idle(self):
        """串行化所有会修改仓库的任务。"""
        if self.current or self.restores.worker or self.window.switching:
            raise BackupError("已有任务正在执行，请稍后重试。")

    async def start(
        self, action: str, operator: str, sid: str | None = None, activation: BackupActivation | None = None,
        owner: str | None = None, mode: BackupMode | None = None,
    ) -> BackupJob:
        """分配任务后立即返回；已受理的任务独立于请求连接。"""
        async with self.guard:
            self.ensure_idle()
            settings = get_settings()
            vault = await asyncio.to_thread(Vault.configured, settings, allow_setup=bool(activation))
            if activation and (
                not activation.key_saved or activation.setup_id != await asyncio.to_thread(lambda: vault.setup_id)
            ):
                raise BackupError("请确认已保存本次设置的恢复密钥。")
            if sid and not (vault.snapshots / f"{sid}.meta").is_file():
                raise BackupError("恢复点不存在。")
            progress = Progress(action, sid or uuid4().hex, operator)
            progress.job.mode = mode
            if action == "export" and owner:
                self.exports.owners[progress.job.id] = owner
            self.current = progress
            self.worker = asyncio.create_task(self.run(vault, settings, progress, activation), name="platform-backup")
            return progress.job.model_copy()

    def stop(self, job_id: str, operator: str):
        """只取消指定任务，过期页面不得取消下一轮。"""
        if (
            not self.current
            or self.current.job.id != job_id
            or self.current.job.action == "delete"
            or self.current.job.phase == "回收过期备份"
        ):
            raise BackupError("任务已结束或已进入不可取消的清理阶段。")
        self.current.cancel.set()
        logger.info("管理员 %s 请求取消备份任务 %s", operator, job_id)
        return self.current.job.model_copy()

    async def run(self, vault, settings, progress, activation):
        """捕捉仓库自身故障，确保后台任务异常不会卡住调度。"""
        job = progress.job
        try:
            await asyncio.to_thread(self.execute, vault, settings, progress, activation)
        except Exception as exc:  # noqa: BLE001 - 隔离任务线程并确保最终始终解除忙碌状态
            job.status = "failed"
            job.message = (
                str(exc)
                if isinstance(exc, BackupError)
                else "仓库不可写或无法保存任务记录，请检查磁盘与目录权限。"
            )
            job.finished_at = utc_now()
        finally:
            logger.info("平台备份任务结束 %s", job.model_dump())
            self.usage = (0.0, 0, 0)
            self.last = job
            if job.status != "succeeded":
                self.exports.owners.pop(job.id, None)
            self.current = None

    def execute(self, vault, settings, progress, activation):
        """从受理到回收持有文件锁；恢复点和任务记录分别原子提交。"""
        job = progress.job
        auto = job.operator == "scheduler"
        logger.info("开始平台备份任务 %s", job.model_dump())
        with vault.exclusive(initialize=job.action == "create" and not activation and bool(settings.backup_key_file)):
            if activation and activation.setup_id != vault.setup_id:
                raise BackupError("备份设置已变化，请刷新后重试。")
            record(vault, job)
            try:
                if job.action == "create":
                    zone = ZoneInfo(settings.app_timezone)
                    if auto:
                        now = utc_now().astimezone(zone)
                        due = schedule(vault, now)
                        if not due or due > now:
                            raise Cancelled("计划已变更。")
                        vault.write("scheduled", now.date().isoformat())
                    try:
                        policy = activation.policy if activation else vault.policy()
                        if job.mode:
                            policy = policy.model_copy(update={"mode": job.mode})
                        asyncio.run(create(vault, settings, self.window, progress, auto, policy))
                        if activation:
                            commit_policy(vault, activation.policy)
                            job.message = "首次备份完整性与版本检查通过，备份策略已保存。"
                    finally:
                        vault.discard_unpublished(job.snapshot_id)
                    progress.begin("回收过期备份")
                    try:
                        remove = expired(vault.history(), vault.policy(), zone) if auto else set()
                        vault.collect(remove)
                        logger.info("备份自动回收 %s", sorted(remove))
                    except (BackupError, OSError, ValueError, KeyError, TypeError):
                        job.message = "快照已保存，但仓库清理失败，请检查其他恢复点。"
                elif job.action == "verify":
                    item = vault.summary(job.snapshot_id)
                    validate(vault, item, progress)
                    compatible(item)
                    job.mode = item.mode
                    job.message = ("轻量回滚点校验通过，未检查外部文件。"
                                   if item.mode == "lightweight" else "文件、密钥与迁移版本校验通过。恢复时还需检查目标空间和权限。")
                elif job.action == "export":
                    item = vault.summary(job.snapshot_id)
                    job.mode = item.mode
                    self.exports.build(vault, item, progress, settings)
                    scope = "轻量包不含外部文件。" if item.mode == "lightweight" else ""
                    job.message = scope + "加密包已生成，请在一小时内下载并单独保管原恢复密钥。"
                elif job.action == "delete":
                    vault.summary(job.snapshot_id)
                    progress.begin("删除并回收无引用文件")
                    vault.collect({job.snapshot_id})
                else:
                    raise BackupError("未知备份操作。")
                job.status = "succeeded"
            except (BackupError, SnapshotError) as exc:
                job.status = "cancelled" if isinstance(exc, Cancelled) else "failed"
                job.message = str(exc)
            except Exception as exc:  # noqa: BLE001 - 第三方存储和数据库驱动的错误不得携带凭据进入任务记录
                job.status = "failed"
                job.message = f"任务失败（{type(exc).__name__}），请检查源存储、数据库及仓库空间。"
            finally:
                job.finished_at = utc_now()
                record(vault, job)

    async def scheduler(self):
        """每 30 秒检查一次，兼容默认挂载与显式指定的仓库。"""

        def due(settings):
            now = utc_now().astimezone(ZoneInfo(settings.app_timezone))
            try:
                vault = Vault.configured(settings, allow_setup=True)
            except SetupError as exc:
                if exc.state in {"not_initialized", "unsupported"} or (
                    exc.state == "storage_unavailable" and not settings.backup_root
                ):
                    return False
                raise
            when = schedule(vault, now)
            return when and when <= now

        initial = True
        while True:
            settings = get_settings()
            if not self.current and not self.restores.worker and not self.window.switching:
                try:
                    async with self.guard:
                        await self.restores.initialize()
                        await self.restores.reap()
                        if not self.current:
                            await asyncio.to_thread(self.exports.clean, initial)
                            initial = False
                except Exception as exc:  # noqa: BLE001 - 暂存清理失败不能阻断定时备份
                    logger.warning("恢复暂存回收失败 %s", type(exc).__name__)
                try:
                    if await asyncio.to_thread(due, settings):
                        await self.start("create", "scheduler")
                except Exception as exc:  # noqa: BLE001 - 挂载短暂丢失不能终止周期调度
                    logger.warning("备份计划检查失败 %s", type(exc).__name__)
            await asyncio.sleep(30)

    async def shutdown(self):
        """停机时先请求取消并等备份线程释放维护锁，不能直接取消线程。"""
        if self.current:
            self.current.cancel.set()
        if self.worker:
            await self.worker
        await self.restores.shutdown()
