"""文件功能：为协作测试提供互不共享 Cookie 的五个账号和两个工作空间。"""

from contextlib import AsyncExitStack
from types import SimpleNamespace

import pytest
from httpx import ASGITransport, AsyncClient

from app.db.session import get_session_factory
from app.models.workspace import WorkspaceMember


@pytest.fixture
async def team(authenticated_client: AsyncClient):
    """创建普通账号，甲拥有 A，乙拥有 B，平台管理员不加入任何空间。"""

    admin = authenticated_client
    ids, clients = {}, {}
    async with AsyncExitStack() as stack:
        for name in ("owner", "editor", "viewer", "guest"):
            response = await admin.post("/api/users", json={
                "username": name, "display_name": name, "password": "Pass123456!",
                "role": "workspace_user", "status": "active",
            })
            assert response.status_code == 201, response.text
            ids[name] = response.json()["id"]
            client = await stack.enter_async_context(AsyncClient(
                transport=ASGITransport(app=admin._transport.app), base_url=admin.base_url,
            ))
            login = await client.post("/api/auth/login", json={"username": name, "password": "Pass123456!"})
            assert login.status_code == 200
            clients[name] = client
        a, b = [(await clients[name].post("/api/workspaces", json={"name": name})).json()["id"]
                for name in ("owner", "editor")]
        async with get_session_factory()() as session:
            for name, role in (("editor", "member"), ("viewer", "viewer")):
                session.add(WorkspaceMember(workspace_id=a, user_id=ids[name], role=role, status="active"))
            await session.commit()
        yield SimpleNamespace(**clients, ids=ids, a=a, b=b, admin=admin, url=f"/api/workspaces/{a}")
