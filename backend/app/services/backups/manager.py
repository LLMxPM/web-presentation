"""文件功能：单进程调度手动与自动备份、互斥校验和回收，并持久化任务记录。"""

import asyncio
import logging
import time
from datetime import datetime, timedelta
from uuid import uuid4
from zoneinfo import ZoneInfo

from app.core.config import get_settings
from app.core.time_utils import utc_now
from app.db.backup import SnapshotError
from app.schemas.backup import BackupJob, BackupOverview, BackupPolicy

from .crypto import BackupError, Cancelled
from .engine import compatible, create, validate
from .progress import Progress
from .vault import Vault, expired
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


class BackupManager:
    """控制面只在主事件循环分配任务，长耗时 IO 固定在独立线程。"""

    def __init__(self):
        self.window = WriteWindow()
        self.current: Progress | None = None
        self.worker: asyncio.Task | None = None
        self.guard = asyncio.Lock()
        self.usage = (0.0, 0, 0)
        self.last: BackupJob | None = None

    def overview(self) -> BackupOverview:
        """活跃任务从内存读取进度，目录大小短期缓存避免反复扫描 NAS。"""
        zone = get_settings().app_timezone
        try:
            vault = Vault.configured(get_settings())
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
            return BackupOverview(
                available=True,
                timezone=zone,
                directory=str(vault.root),
                used_bytes=self.usage[1],
                free_bytes=self.usage[2],
                policy=vault.policy(),
                snapshots=vault.history(),
                jobs=jobs,
                maintenance=self.window.closed,
                next_run=schedule(vault, utc_now().astimezone(ZoneInfo(zone))),
            )
        except BackupError as exc:
            return BackupOverview(available=False, timezone=zone, notice=str(exc))
        except (OSError, ValueError, KeyError, TypeError):
            return BackupOverview(
                available=False, timezone=zone, notice="无法读取备份仓库，请检查目录权限、挂载和清单。"
            )

    async def save(self, policy: BackupPolicy, operator: str):
        """手动开启计划只影响未来时间点，避免保存后立即进入维护。"""

        def write():
            vault = Vault.configured(get_settings())
            with vault.exclusive(initialize=True):
                old = vault.policy()
                if policy.enabled and (not old.enabled or old.time != policy.time):
                    now = utc_now().astimezone(ZoneInfo(get_settings().app_timezone))
                    if now.strftime("%H:%M") >= policy.time:
                        vault.write("scheduled", now.date().isoformat())
                vault.write("policy", policy.model_dump())

        async with self.guard:
            self.ensure_idle()
            await asyncio.to_thread(write)
            logger.info("管理员 %s 修改备份策略 %s", operator, policy.model_dump())
        return policy

    def ensure_idle(self):
        """串行化所有会修改仓库的任务。"""
        if self.current:
            raise BackupError("已有任务正在执行，请稍后重试。")

    async def start(self, action: str, operator: str, sid: str | None = None) -> BackupJob:
        """分配任务后立即返回；已受理的任务独立于请求连接。"""
        async with self.guard:
            self.ensure_idle()
            settings = get_settings()
            vault = await asyncio.to_thread(Vault.configured, settings)
            if sid and not (vault.snapshots / f"{sid}.meta").is_file():
                raise BackupError("恢复点不存在。")
            progress = Progress(action, sid or uuid4().hex, operator)
            self.current = progress
            self.worker = asyncio.create_task(self.run(vault, settings, progress), name="platform-backup")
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

    async def run(self, vault, settings, progress):
        """捕捉仓库自身故障，确保后台任务异常不会卡住调度。"""
        job = progress.job
        try:
            await asyncio.to_thread(self.execute, vault, settings, progress)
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
            self.current = None

    def execute(self, vault, settings, progress):
        """从受理到回收持有文件锁；恢复点和任务记录分别原子提交。"""
        job = progress.job
        auto = job.operator == "scheduler"
        logger.info("开始平台备份任务 %s", job.model_dump())
        with vault.exclusive(initialize=job.action == "create"):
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
                        asyncio.run(create(vault, settings, self.window, progress, auto))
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
                    job.message = "文件、密钥与迁移版本校验通过。恢复时还需检查目标空间和权限。"
                else:
                    vault.summary(job.snapshot_id)
                    progress.begin("删除并回收无引用文件")
                    vault.collect({job.snapshot_id})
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
        """每 30 秒检查一次，不依赖数据库任务表，未配置时不访问文件系统。"""

        def due(settings):
            now = utc_now().astimezone(ZoneInfo(settings.app_timezone))
            when = schedule(Vault.configured(settings), now)
            return when and when <= now

        while True:
            settings = get_settings()
            if settings.backup_root and not self.current:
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
