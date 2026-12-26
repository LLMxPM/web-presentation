"""文件功能：验证后台循环错误退避与重复日志节流器的退避计算、DB 摘要、堆栈控制与恢复逻辑。"""

from __future__ import annotations

import logging

from sqlalchemy.exc import OperationalError
from sqlalchemy.exc import TimeoutError as SQLAlchemyTimeoutError

from app.core.background_loop_guard import BackgroundLoopErrorGuard


class _FakeClock:
    """可控单调时钟，便于测试节流时间窗。"""

    def __init__(self, initial: float = 100.0) -> None:
        self.now = initial

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def test_guard_applies_exponential_backoff_and_caps_at_max() -> None:
    """连续失败应按指数退避返回休眠时长并封顶 max_backoff。"""

    clock = _FakeClock()
    guard = BackgroundLoopErrorGuard(
        loop_name="demo-loop",
        base_interval=0.5,
        max_backoff=10.0,
        log_repeat_interval=60.0,
        clock=clock,
    )
    logger = logging.getLogger("test.background_loop_guard.backoff")

    delays = [
        guard.record_failure(logger, RuntimeError("boom"), event="demo.failed", message="失败")
        for _ in range(6)
    ]

    assert delays == [1.0, 2.0, 4.0, 8.0, 10.0, 10.0]


def test_guard_summarizes_db_connectivity_error_without_traceback_and_throttles(caplog) -> None:
    """数据库断连应输出单行摘要（无堆栈），窗口内重复失败被抑制并在到期后汇总。"""

    clock = _FakeClock()
    guard = BackgroundLoopErrorGuard(
        loop_name="db-loop",
        base_interval=1.0,
        max_backoff=30.0,
        log_repeat_interval=60.0,
        clock=clock,
    )
    logger = logging.getLogger("test.background_loop_guard.db")
    db_exc = OperationalError("SELECT 1", {}, OSError(10065, "Connect call failed"))

    with caplog.at_level(logging.INFO, logger=logger.name):
        guard.record_failure(
            logger,
            db_exc,
            event="db.failed",
            message="轮询失败",
            database_url="postgresql+asyncpg://user:secret@127.0.0.1:5432/app",
        )
        clock.advance(5.0)
        guard.record_failure(
            logger,
            db_exc,
            event="db.failed",
            message="轮询失败",
            database_url="postgresql+asyncpg://user:secret@127.0.0.1:5432/app",
        )
        clock.advance(5.0)
        guard.record_failure(
            logger,
            db_exc,
            event="db.failed",
            message="轮询失败",
            database_url="postgresql+asyncpg://user:secret@127.0.0.1:5432/app",
        )
        clock.advance(55.0)
        guard.record_failure(
            logger,
            db_exc,
            event="db.failed",
            message="轮询失败",
            database_url="postgresql+asyncpg://user:secret@127.0.0.1:5432/app",
        )

    assert len(caplog.records) == 2
    assert all(record.exc_info is None for record in caplog.records)
    assert "secret" not in caplog.records[0].getMessage()
    assert caplog.records[1].suppressed_failures == 2  # type: ignore[attr-defined]


def test_guard_reports_pool_timeout_separately(caplog) -> None:
    """池耗尽保留后台事件名，与同类型的普通连接超时分别节流。"""
    guard = BackgroundLoopErrorGuard(loop_name="queue", base_interval=1)
    logger = logging.getLogger("test.background_loop_guard.pool")
    for code in (None, "3o7r", "3o7r"):
        guard.record_failure(
            logger, SQLAlchemyTimeoutError("connection timed out", code=code),
            event="queue.failed", message="轮询失败", database_url="sqlite+aiosqlite:///test.db",
        )

    assert len(caplog.records) == 2
    first, second = caplog.records
    assert not hasattr(first, "db_error")
    assert second.db_error == "pool_timeout" and second.event == "queue.failed"
    assert "连接池等待超时" in second.getMessage()
    assert "DATABASE_CONNECT_TIMEOUT_SECONDS" not in second.getMessage()


def test_guard_logs_traceback_once_for_non_db_error_changes_and_recovery(caplog) -> None:
    """非 DB 异常首次与类型切换时保留堆栈，节流后单行汇总，恢复时输出一条 INFO。"""

    clock = _FakeClock()
    guard = BackgroundLoopErrorGuard(
        loop_name="worker-loop",
        base_interval=1.0,
        max_backoff=30.0,
        log_repeat_interval=60.0,
        clock=clock,
    )
    logger = logging.getLogger("test.background_loop_guard.recovery")

    with caplog.at_level(logging.INFO, logger=logger.name):
        # 连续成功不打恢复日志
        guard.record_success(logger, event="worker.recovered", message="已恢复")
        assert len(caplog.records) == 0

        try:
            raise ValueError("bad value")
        except ValueError as exc:
            guard.record_failure(logger, exc, event="worker.failed", message="任务失败")
            clock.advance(2.0)
            guard.record_failure(logger, exc, event="worker.failed", message="任务失败")
            clock.advance(60.0)
            guard.record_failure(logger, exc, event="worker.failed", message="任务失败")

        try:
            raise KeyError("missing key")
        except KeyError as exc:
            clock.advance(1.0)
            guard.record_failure(logger, exc, event="worker.failed", message="任务失败")

        guard.record_success(logger, event="worker.recovered", message="已恢复")
        guard.record_success(logger, event="worker.recovered", message="已恢复")

    assert len(caplog.records) == 4
    assert caplog.records[0].exc_info is not None
    assert caplog.records[1].exc_info is None
    assert caplog.records[1].suppressed_failures == 1  # type: ignore[attr-defined]
    assert caplog.records[2].exc_info is not None
    assert caplog.records[3].levelname == "INFO"
    assert caplog.records[3].event == "worker.recovered"  # type: ignore[attr-defined]
    assert caplog.records[3].previous_failures == 4  # type: ignore[attr-defined]
