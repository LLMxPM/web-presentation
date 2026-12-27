"""文件功能：创建异步数据库引擎与会话工厂，并对外提供依赖注入接口。"""

import asyncio
import logging
import time
from collections.abc import AsyncGenerator

from sqlalchemy import event
from sqlalchemy.engine import make_url
from sqlalchemy.engine.url import URL
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import QueuePool

from app.ai.run_write_fence import AgentRunWriteFenceLost, current_agent_run_write_fence
from app.core.config import get_settings
from app.core.time_utils import utc_now
from app.db import metrics as write_path_metrics

logger = logging.getLogger(__name__)

_engine: AsyncEngine | None = None
_session_factory: async_sessionmaker[AsyncSession] | None = None


class AgentWriteGuardedAsyncSession(AsyncSession):
    """在 Agent 后台续跑上下文中为每次数据库提交自动校验写围栏。"""

    async def commit(self) -> None:
        """提交前在同一事务锁定围栏，失去租约时回滚全部业务写入。"""

        grants = self.info.get("workspace_grants")
        if grants:
            from app.services.workspace_access import verify_grant

            try:
                for key in sorted(grants):
                    await verify_grant(self, grants[key], lock=True)
                for wid in self.info.get("unversioned_workspaces", ()):
                    from app.services.edit_revision import require_baseline

                    await require_baseline(self, wid, None, "revision")
            except Exception:
                await self.rollback()
                raise
        write_fence = current_agent_run_write_fence()
        if write_fence is not None:
            try:
                await write_fence.ensure_owned(self, now=utc_now())
            except AgentRunWriteFenceLost:
                await self.rollback()
                raise
        await super().commit()


def get_engine() -> AsyncEngine:
    """按需初始化数据库引擎，避免导入时就触发连接。"""

    global _engine
    if _engine is None:
        settings = get_settings()
        database_url = settings.database_url
        _engine = create_async_engine(
            database_url,
            future=True,
            connect_args=_build_connect_args(
                database_url,
                settings.database_connect_timeout_seconds,
            ),
        )
        _configure_sqlite_engine(_engine, database_url, settings.database_connect_timeout_seconds)
        if settings.database_write_path_metrics_enabled:
            write_path_metrics.set_metrics_enabled(True)
            _install_sql_metrics_listeners(_engine)
    return _engine


def pool_timeout_log_fields() -> dict[str, int | float | str]:
    """超时后只采集现有池的瞬时状态，避免异常处理再次初始化引擎或借连接。"""

    fields: dict[str, int | float | str] = {"db_error": "pool_timeout"}
    pool = _engine.pool if _engine is not None else None
    if isinstance(pool, QueuePool):
        fields.update(
            pool_size=pool.size(),
            pool_checked_out=pool.checkedout(),
            pool_overflow=max(0, pool.overflow()),
            pool_timeout_seconds=pool.timeout(),
        )
    return fields


def get_session_factory() -> async_sessionmaker[AsyncSession]:
    """获取异步会话工厂，供依赖注入和服务层复用。"""

    global _session_factory
    if _session_factory is None:
        _session_factory = async_sessionmaker(
            bind=get_engine(),
            class_=AgentWriteGuardedAsyncSession,
            expire_on_commit=False,
            autoflush=False,
        )
    return _session_factory


async def reset_database_state() -> None:
    """重置数据库引擎与会话工厂，供测试在切换数据库 URL 时复用。"""

    global _engine, _session_factory
    if _engine is not None:
        await _engine.dispose()
    _engine = None
    _session_factory = None


async def get_db_session() -> AsyncGenerator[AsyncSession, None]:
    """为 FastAPI 路由提供会话，并在请求取消时用独立任务完整关闭事务。"""

    session = get_session_factory()()
    try:
        yield session
    finally:
        close_task = asyncio.create_task(session.close())
        try:
            await asyncio.shield(close_task)
        except asyncio.CancelledError:
            close_task.add_done_callback(_consume_detached_session_close_result)
            raise


def _consume_detached_session_close_result(task: asyncio.Task[None]) -> None:
    """消费二次取消后仍在后台完成的会话关闭结果。"""

    try:
        task.result()
    except asyncio.CancelledError:
        return
    except Exception:  # noqa: BLE001
        logger.exception("Detached database session close failed")


def _build_connect_args(database_url: str, timeout_seconds: float) -> dict[str, object]:
    """按数据库驱动生成连接参数，统一约束连接等待时间。"""

    try:
        driver_name = make_url(database_url).drivername
    except Exception:  # noqa: BLE001
        return {}

    if driver_name == "postgresql+asyncpg":
        return {"timeout": timeout_seconds}
    if driver_name.startswith("postgresql+psycopg"):
        return {"connect_timeout": max(1, int(timeout_seconds))}
    if driver_name.startswith("sqlite"):
        return {"timeout": timeout_seconds}
    return {}


def _configure_sqlite_engine(engine: AsyncEngine, database_url: str, timeout_seconds: float) -> None:
    """为 SQLite 连接启用外键、锁等待和文件库 WAL，提升轻量部署可靠性。"""

    try:
        url = make_url(database_url)
    except Exception:  # noqa: BLE001
        return
    if not url.drivername.startswith("sqlite"):
        return

    busy_timeout_ms = max(1, int(timeout_seconds * 1000))
    enable_wal = _is_file_sqlite_database(url)

    @event.listens_for(engine.sync_engine, "connect")
    def _set_sqlite_pragmas(dbapi_connection, _: object) -> None:  # noqa: ANN001
        cursor = dbapi_connection.cursor()
        try:
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.execute(f"PRAGMA busy_timeout={busy_timeout_ms}")
            if enable_wal:
                cursor.execute("PRAGMA journal_mode=WAL")
        finally:
            cursor.close()


def _is_file_sqlite_database(url: URL) -> bool:
    """判断 SQLite URL 是否指向持久化文件；内存库不启用 WAL。"""

    database = str(url.database or "").strip()
    if not database:
        return False
    return database not in {":memory:", "file::memory:"}


def _install_sql_metrics_listeners(engine: AsyncEngine) -> None:
    """挂载 SQL 执行打点；仅在 database_write_path_metrics_enabled 时安装。"""

    @event.listens_for(engine.sync_engine, "before_cursor_execute")
    def _before_cursor_execute(conn, cursor, statement, parameters, context, executemany):  # noqa: ANN001
        conn.info["write_path_sql_started_at"] = time.perf_counter()

    @event.listens_for(engine.sync_engine, "after_cursor_execute")
    def _after_cursor_execute(conn, cursor, statement, parameters, context, executemany):  # noqa: ANN001
        started_at = conn.info.pop("write_path_sql_started_at", None)
        if started_at is None:
            return
        duration_ms = (time.perf_counter() - started_at) * 1000.0
        rowcount = getattr(cursor, "rowcount", None)
        write_path_metrics.record_sql(
            statement=statement,
            duration_ms=duration_ms,
            rowcount=rowcount if isinstance(rowcount, int) and rowcount >= 0 else None,
        )
