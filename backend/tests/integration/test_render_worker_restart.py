"""文件功能：验证 Renderer 在同步间隔内重启或槽位代次变化后，调度器不会派发旧票据。"""

import time
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from httpx import AsyncClient

from app.db.session import get_session_factory
from app.services.rendering.coordinator import RenderCoordinator
from app.services.rendering.repository import RenderRepository
from app.services.rendering.target_resolver import WorkerEndpoint
from tests.integration.test_concurrency_quotas import _get_latest_attempt, _make_render_request, _make_render_worker
from tests.integration.test_project_build import create_active_project
from tests.unit.test_render_static_dispatch import _capabilities


@pytest.mark.parametrize(("epoch", "generation"), [("epoch-2", 0), ("epoch-1", 7)])
async def test_dispatch_refreshes_stale_worker_before_sending_ticket(
    authenticated_client: AsyncClient,
    epoch: str,
    generation: int,
) -> None:
    """旧预约必须立即释放，下轮用真实心跳恢复，只有新预约能发往 Renderer。"""

    workspace_id, project_id = await create_active_project(authenticated_client)
    factory = get_session_factory()
    worker = _make_render_worker(worker_id="worker-1")
    request = _make_render_request(request_key="restart", workspace_id=workspace_id, project_id=project_id)
    request.snapshot_ref = {"artifact_id": "a", "input_digest": request.input_digest}
    async with factory() as session:
        session.add_all([worker, request])
        await session.commit()
        request_id = request.id

    endpoint = WorkerEndpoint(worker_id=worker.worker_id, base_url=worker.service_base_url)
    targets = SimpleNamespace(
        worker_endpoints=lambda: [endpoint],
        asset_base_url=lambda: "http://assets.example",
        platform_asset_base_url=lambda: "http://platform.example",
    )
    credentials = SimpleNamespace(
        load_secret=lambda: b"unit-test-secret",
        decrypt_sensitive_payload=lambda _: {"preview_token": "tok", "preview_url": "http://runtime.example/preview"},
    )
    coord = RenderCoordinator(session_factory=factory, target_resolver=targets, credential_service=credentials)
    caps = replace(
        _capabilities(v2=True), worker_epoch=epoch, slot_generation=generation, render_profile_digest="profile.v1",
    )
    coord.client.fetch_capabilities = AsyncMock(return_value=caps)
    send = AsyncMock(return_value=SimpleNamespace(request_digest=request.request_digest))
    coord.client.dispatch_execution = send
    coord._last_worker_sync_at = time.monotonic()
    assert not coord._should_sync_workers()
    async with factory() as session:
        await coord._dispatch_once(session, RenderRepository(session))
    send.assert_not_awaited()
    assert coord._should_sync_workers()
    async with factory() as session:
        old = await _get_latest_attempt(session, request_id)
        assert old is not None and old.active_occupancy == 0 and old.dispatched_at is None
        queued = await RenderRepository(session).get_request(request_id)
        assert queued is not None and queued.status == "retry_wait"

    # 用真实 tick 验证按需同步、重新预约和签票。接管后的远端执行状态不在本测试范围。
    coord._last_screenshot_cleanup = time.monotonic()
    coord._reconcile_running = AsyncMock(return_value=0)
    assert await coord.tick() == 1
    send.assert_awaited_once()
    ticket = send.await_args.args[1].admission_ticket
    assert (ticket.worker_epoch, ticket.slot_generation) == (epoch, generation + 1)
    async with factory() as session:
        current = await _get_latest_attempt(session, request_id)
        assert current is not None and current.status == "accepted"
        assert await RenderRepository(session).count_active_attempts(workspace_id=workspace_id) == 1
