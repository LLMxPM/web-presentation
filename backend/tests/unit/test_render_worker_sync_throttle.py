"""文件功能：验证 RenderCoordinator 的 Worker 能力同步节流、待派发按需刷新及探测失败日志节流。"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

from render_contracts.errors import ERROR_CODE_SERVICE_UNAVAILABLE, RenderError, RenderExecutionError

from app.services.rendering import coordinator as coordinator_module
from app.services.rendering.coordinator import RenderCoordinator


def _fake_session_factory():
    """构造最小异步会话上下文管理器，避免依赖真实数据库。"""

    session = MagicMock()
    session.commit = AsyncMock()
    session.rollback = AsyncMock()

    @asynccontextmanager
    async def _ctx():
        yield session

    return _ctx


def _idle_repo_stub() -> MagicMock:
    """构造空载调度的 RenderRepository 替身。"""

    repo = MagicMock()
    repo.expire_requests = AsyncMock()
    repo.release_expired_attempt_leases = AsyncMock()
    repo.ensure_workers_from_config = AsyncMock(return_value=[])
    repo.upsert_worker_heartbeat = AsyncMock()
    repo.list_cancelled_active_attempts = AsyncMock(return_value=[])
    repo.lock_scheduler_state_for_queue_admission = AsyncMock()
    repo.count_active_attempts = AsyncMock(return_value=0)
    repo.get_scheduler_state = AsyncMock(return_value=SimpleNamespace(cursor_category="interactive"))
    repo.select_dispatch_candidate = AsyncMock(return_value=None)
    repo.list_idle_workers = AsyncMock(return_value=[])
    repo.list_active_attempts = AsyncMock(return_value=[])
    return repo


async def test_coordinator_throttles_worker_sync_and_refreshes_on_demand(monkeypatch) -> None:
    """空载连续 tick 应节流能力探测，超时后恢复同步，且缺空闲 Worker 时下轮立即刷新。"""

    now = [100.0]
    monkeypatch.setattr(coordinator_module.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(
        coordinator_module,
        "get_settings",
        lambda: SimpleNamespace(
            render_scheduler_poll_interval_seconds=0.25,
            render_worker_sync_interval_seconds=10.0,
            render_global_concurrency=1,
            render_workspace_concurrency=1,
            render_profile_digest="profile.v1",
            render_workers_config=[{"worker_id": "worker-1", "base_url": "http://127.0.0.1:7400"}],
            database_url="sqlite+aiosqlite:///test.db",
        ),
    )
    repo = _idle_repo_stub()
    monkeypatch.setattr(coordinator_module, "RenderRepository", lambda _session: repo)
    client = SimpleNamespace(
        fetch_capabilities=AsyncMock(
            return_value=SimpleNamespace(
                worker_id="worker-1",
                worker_epoch="epoch-1",
                render_profile_digest="profile.v1",
                environment_summary={},
                slot_state="idle",
                slot_generation=1,
            )
        ),
        validate_profile=MagicMock(),
    )
    coord = RenderCoordinator(session_factory=_fake_session_factory(), client=client)
    coord._last_screenshot_cleanup = now[0]

    # 第 1 次 tick 触发首次能力同步
    await coord.tick()
    assert client.fetch_capabilities.await_count == 1

    # 1 秒后再次空载 tick：未到 10s 周期，跳过能力同步
    now[0] += 1.0
    await coord.tick()
    assert client.fetch_capabilities.await_count == 1

    # 超过 10s 同步周期后，再次触发能力同步
    now[0] += 10.0
    await coord.tick()
    assert client.fetch_capabilities.await_count == 2

    # 存在待派发任务但无空闲 Worker：应置位 _worker_sync_needed，下一轮 0.25s 后立即同步
    repo.select_dispatch_candidate = AsyncMock(return_value=SimpleNamespace(id=1, workspace_id=1))
    repo.request_has_unreleased_attempt = AsyncMock(return_value=False)
    now[0] += 0.25
    await coord.tick()
    assert client.fetch_capabilities.await_count == 2
    assert coord._worker_sync_needed is True

    repo.select_dispatch_candidate = AsyncMock(return_value=None)
    now[0] += 0.25
    await coord.tick()
    assert client.fetch_capabilities.await_count == 3


async def test_sync_workers_throttles_capability_failures_and_logs_recovery(caplog) -> None:
    """Worker 能力探测连续失败应在窗口内节流告警，恢复后输出一条恢复 INFO。"""

    clock = [10.0]
    endpoint = SimpleNamespace(worker_id="worker-1", base_url="http://127.0.0.1:7400")
    client = SimpleNamespace(
        fetch_capabilities=AsyncMock(
            side_effect=RenderExecutionError(
                RenderError.from_code(ERROR_CODE_SERVICE_UNAVAILABLE, message="offline", stage="capabilities")
            )
        ),
        validate_profile=MagicMock(),
    )
    coord = RenderCoordinator(
        session_factory=_fake_session_factory(),
        client=client,
        target_resolver=SimpleNamespace(worker_endpoints=lambda: [endpoint]),
    )
    guard = coord._get_worker_sync_guard("worker-1")
    guard._clock = lambda: clock[0]

    session = MagicMock()
    session.commit = AsyncMock()
    repo = MagicMock()
    repo.ensure_workers_from_config = AsyncMock(return_value=[])
    repo.upsert_worker_heartbeat = AsyncMock()

    with caplog.at_level(logging.INFO, logger=coordinator_module.logger.name):
        await coord._sync_workers(session, repo)
        clock[0] += 10.0
        await coord._sync_workers(session, repo)
        clock[0] += 10.0
        await coord._sync_workers(session, repo)

        client.fetch_capabilities = AsyncMock(
            return_value=SimpleNamespace(
                worker_id="worker-1",
                worker_epoch="epoch-1",
                render_profile_digest="profile.v1",
                environment_summary={},
                slot_state="idle",
                slot_generation=2,
            )
        )
        clock[0] += 10.0
        await coord._sync_workers(session, repo)

    events = [getattr(record, "event", None) for record in caplog.records]
    assert events == [
        "render.worker.capabilities.failed",
        "render.worker.capabilities.recovered",
    ]
    assert caplog.records[1].previous_failures == 3  # type: ignore[attr-defined]
    assert caplog.records[1].suppressed_failures == 2  # type: ignore[attr-defined]
