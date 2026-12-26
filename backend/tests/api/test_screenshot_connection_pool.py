"""文件功能：用单连接 SQLite 池验证截图并发、文件交付前释放连接和真实取连接超时日志。"""

import asyncio
import hashlib
from contextlib import asynccontextmanager
from functools import partial

import pytest
from sqlalchemy.ext.asyncio import create_async_engine

from app.db import session as db
from app.models.api_access_token import ApiAccessToken
from app.models.page import Page
from app.models.page_screenshot_artifact import PageScreenshotArtifact
from app.schemas.api_access_token import ApiAccessTokenCreateRequest
from app.services.api_access_token_service import ApiAccessTokenService
from app.services.object_storage_service import ObjectStorageService

PNG = b"historical-screenshot"
DIGEST = hashlib.sha256(PNG).hexdigest()


async def _single_connection(monkeypatch, *, timeout: float) -> None:
    """复用客户端的隔离库，禁止溢出连接，使一次嵌套借用也能稳定暴露。"""
    await db.reset_database_state()
    monkeypatch.setattr(
        db,
        "create_async_engine",
        partial(create_async_engine, pool_size=1, max_overflow=0, pool_timeout=timeout),
    )


@pytest.mark.parametrize("external", [False, True], ids=["editor", "external"])
async def test_concurrent_screenshots_release_before_storage(
    authenticated_client, monkeypatch, tmp_path, external
):
    """32 个请求全部进入文件读取后才交付正文，期间唯一连接必须可用。"""
    client = authenticated_client
    workspace = await client.post(
        "/api/workspaces", json={"name": "截图并发", "status": "active"}
    )
    assert workspace.status_code == 200
    wid = workspace.json()["id"]
    count = 32
    headers = {}
    urls = []
    async with db.get_session_factory()() as session:
        pages = [
            Page(
                workspace_id=wid,
                code=f"pool-{i}",
                title=f"截图 {i}",
                page_content="<template/>",
                created_by=1,
                updated_by=1,
            )
            for i in range(count)
        ]
        session.add_all(pages)
        await session.flush()
        for page in pages:
            # 历史图只能由映射表找到，直接拼接默认对象键会读不到文件。
            key = f"page-screenshots/staged/{page.id}/{'a' * 32}/{DIGEST}.png"
            session.add(
                PageScreenshotArtifact(
                    artifact_id=f"shot-{page.id}",
                    workspace_id=wid,
                    page_id=page.id,
                    sha256=DIGEST,
                    storage_key=key,
                )
            )
            prefix = "/api/v1" if external else "/api"
            urls.append(f"{prefix}/pages/{page.id}/screenshots/{DIGEST}/content")
        await session.commit()
        if external:
            token = await ApiAccessTokenService(session).create_token(
                user_id=1,
                payload=ApiAccessTokenCreateRequest(
                    name="截图只读", workspace_ids=[wid], scopes=["page:read"]
                ),
            )
            headers = {
                "Authorization": f"Bearer {token.token}",
                "X-Workspace-ID": str(wid),
            }

    await _single_connection(monkeypatch, timeout=5)
    png = tmp_path / "shot.png"
    png.write_bytes(PNG)
    barrier = asyncio.Barrier(count)

    @asynccontextmanager
    async def slow_open(self, key, *, expected_sha256):
        """模拟慢存储，所有并发请求到达后检查池，无需依赖固定的睡眠时长。"""
        assert key.startswith("page-screenshots/staged/") and expected_sha256 == DIGEST
        await barrier.wait()
        assert db.get_engine().pool.checkedout() == 0
        yield png

    monkeypatch.setattr(ObjectStorageService, "open_object_for_read", slow_open)
    async with asyncio.timeout(15), asyncio.TaskGroup() as group:
        tasks = [group.create_task(client.get(url, headers=headers)) for url in urls]
    for task in tasks:
        response = task.result()
        assert response.status_code == 200
        assert response.content == PNG
    assert db.get_engine().pool.checkedout() == 0
    if external:
        async with db.get_session_factory()() as session:
            assert (
                await session.get(ApiAccessToken, token.id)
            ).last_used_at is not None


async def test_screenshot_pool_timeout_log(authenticated_client, monkeypatch, caplog):
    """强制耗尽池，验证 503、脱敏路由和池状态，避免把池等待误报成网络故障。"""
    await _single_connection(monkeypatch, timeout=0.05)
    async with db.get_engine().connect():
        response = await authenticated_client.get(
            f"/api/pages/123/screenshots/{DIGEST}/content?token=private"
        )
    assert response.status_code == 503
    assert response.json()["code"] == "DATABASE_UNAVAILABLE"
    (record,) = [
        r for r in caplog.records if getattr(r, "event", None) == "db.pool.timeout"
    ]
    assert record.path == "/api/pages/{page_id}/screenshots/{screenshot_id}/content"
    assert record.method == "GET" and record.db_error == "pool_timeout"
    assert record.pool_checked_out == record.pool_size == 1
    assert record.pool_overflow == 0 and record.pool_timeout_seconds == 0.05
    assert record.duration_ms >= 45
    assert "DATABASE_CONNECT_TIMEOUT_SECONDS" not in record.getMessage()
    assert DIGEST not in record.getMessage() and "private" not in record.getMessage()
