"""文件功能：用独立账号回归共享空间、私人空间及平台管理边界。"""

import pytest

from tests.fixtures.collaboration import team  # noqa: F401

pytestmark = pytest.mark.asyncio


async def test_membership_scope(team):
    """列表、分页总数和详情一致，平台角色不授予数据访问权。"""

    for actor, expected in ((team.owner, {team.a}), (team.editor, {team.a, team.b}),
                            (team.viewer, {team.a}), (team.guest, set()), (team.admin, set())):
        result = (await actor.get("/api/workspaces")).json()
        assert {item["id"] for item in result["items"]} == expected
        assert result["total"] == len(expected)
        for workspace_id in (team.a, team.b):
            detail = await actor.get(f"/api/workspaces/{workspace_id}")
            assert detail.status_code == (200 if workspace_id in expected else 403)


async def test_freeze_authorization_allows_cleanup(team, monkeypatch):
    """关闭试用开关后不能继续扩权，已加入成员可读，所有者仍可撤回和清退。"""
    from app.core.config import get_settings

    settings = get_settings()
    monkeypatch.setattr(settings, "workspace_collaboration_enabled", True)
    outbox = team.url + "/invitations"
    invite = {"username": "guest", "expected_user_id": team.ids["guest"], "role": "viewer"}
    pending = (await team.owner.post(outbox, json=invite)).json()["id"]
    monkeypatch.setattr(settings, "workspace_collaboration_enabled", False)
    assert (await team.editor.get(team.url)).json()["collaboration_enabled"] is False
    attempts = [
        await team.owner.post(outbox, json=invite),
        await team.guest.post(f"/api/me/workspace-invitations/{pending}/accept"),
        await team.owner.patch(team.url + f"/members/{team.ids['viewer']}",
                               json={"role": "member", "expected_revision": 1}),
        await team.owner.post(team.url + "/transfer-ownership", json={
            "target_user_id": team.ids["editor"], "target_revision": 1, "owner_revision": 1,
        }),
    ]
    for response in attempts:
        assert response.status_code == 403 and response.json()["code"] == "COLLABORATION_DISABLED"
    assert (await team.owner.delete(f"{outbox}/{pending}")).status_code == 204
    editor = team.url + f"/members/{team.ids['editor']}"
    reduced = await team.owner.patch(editor, json={"role": "viewer", "expected_revision": 1})
    assert reduced.json()["revision"] == 2
    assert (await team.owner.delete(editor + "?expected_revision=2")).status_code == 204
    assert (await team.viewer.delete(team.url + "/membership?expected_revision=1")).status_code == 204
    assert (await team.owner.get(team.url + "/members")).json()["total"] == 1


async def test_invite_leave_and_rejoin(team, monkeypatch):
    """接受需匹配收件人，退出后不能用旧邀请或旧版本删除再次加入的关系。"""
    from app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "workspace_collaboration_enabled", True)
    url = team.url + "/invitations"
    inbox = "/api/me/workspace-invitations"
    target = {"username": "guest"}
    assert (await team.viewer.post(team.url + "/invitation-target", json=target)).status_code == 403
    user = (await team.owner.post(team.url + "/invitation-target", json=target)).json()
    payload = {**target, "expected_user_id": user["user_id"], "role": "viewer"}
    assert (await team.owner.post(url, json={**payload, "role": "owner"})).status_code == 422
    invitation = await team.owner.post(url, json=payload)
    assert invitation.status_code == 201, invitation.text
    assert (await team.owner.post(url, json=payload)).status_code == 409
    iid = invitation.json()["id"]
    accept = f"{inbox}/{iid}/accept"
    assert (await team.guest.get(inbox)).json()["total"] == 1
    assert (await team.guest.get(team.url)).status_code == 403
    assert (await team.editor.post(accept)).status_code == 404
    assert (await team.guest.post(accept)).json()["my_role"] == "viewer"
    assert (await team.guest.post(accept)).status_code == 200
    assert (await team.guest.delete(team.url + "/membership?expected_revision=1")).status_code == 204
    assert (await team.guest.post(accept)).status_code == 409
    iid = (await team.owner.post(url, json={**payload, "role": "member"})).json()["id"]
    assert (await team.guest.post(f"{inbox}/{iid}/accept")).json()["my_membership_revision"] == 3
    assert (await team.guest.delete(team.url + "/membership?expected_revision=1")).status_code == 409
    assert (await team.owner.get(team.url + "/membership-events")).json()["total"] == 5


async def test_personal_touch_and_handover(team, monkeypatch):
    """最近访问、治理和移交均受真实成员身份约束。"""
    from app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "workspace_collaboration_enabled", True)
    assert (await team.viewer.put(team.url + "/touch")).json()["last_opened_at"]
    assert (await team.owner.get(team.url)).json()["last_opened_at"] is None
    assert (await team.editor.get("/api/workspaces?relation=joined")).json()["total"] == 1
    assert (await team.editor.patch(team.url, json={"name": "x"})).status_code == 403
    assert (await team.owner.delete(team.url)).status_code == 409
    assert (await team.owner.delete(team.url + "/membership?expected_revision=1")).status_code == 409
    payload = {"target_user_id": team.ids["editor"], "target_revision": 1, "owner_revision": 1}
    result = await team.owner.post(team.url + "/transfer-ownership", json=payload)
    assert result.json()["my_role"] == "member", result.text
    assert (await team.owner.patch(team.url, json={"name": "x"})).status_code == 403
    assert (await team.editor.patch(team.url, json={"name": "已交接"})).status_code == 200
    assert (await team.editor.get(team.url + "/members")).json()["total"] == 3


async def test_disabled_owner_recovery(team, monkeypatch):
    """平台管理员不可接管启用中的账号，恢复后也不获得内容访问。"""
    from app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "workspace_collaboration_enabled", True)
    owner = team.ids["owner"]
    payload = {"target_user_id": team.ids["editor"], "target_revision": 1, "owner_revision": 1,
               "owner_user_id": owner, "reason": "成员离职"}
    url = f"/api/admin/workspaces/{team.a}/recover-ownership"
    assert (await team.admin.post(url, json=payload)).status_code == 403
    assert (await team.admin.patch(f"/api/users/{owner}", json={"status": "archived"})).status_code == 200
    assert len((await team.admin.get(f"/api/admin/users/{owner}/owned-workspaces")).json()[0]["candidates"]) == 1
    assert (await team.admin.post(url, json=payload)).status_code == 204
    assert (await team.admin.get(team.url)).status_code == 403
    assert (await team.editor.get(team.url)).json()["my_role"] == "owner"

async def test_content_role_and_token_intersection(team):
    """只读成员即使持有全空间可写 PAT，依然不能修改内容、触发构建或重新生成截图。"""
    from app.db.session import get_session_factory
    from app.schemas.api_access_token import ApiAccessTokenCreateRequest
    from app.services.api_access_token_service import ApiAccessTokenService

    payload = {"name": "协作项目", "workspace_id": team.a}
    project = (await team.editor.post("/api/projects", json=payload)).json()
    path = f"/api/projects/{project['id']}"
    assert (await team.viewer.get(path)).status_code == 200
    assert (await team.viewer.post("/api/projects", json=payload)).status_code == 403
    assert (await team.viewer.patch(path, json={"name": "不可写"})).status_code == 403
    assert (await team.viewer.post(path + "/build-jobs", json={"base_url": "./"})).status_code == 403
    assert (await team.editor.delete(path)).status_code == 403
    assert (await team.editor.patch(path, json={"workspace_id": team.b})).status_code == 409
    async with get_session_factory()() as session:
        token = await ApiAccessTokenService(session).create_token(
            user_id=team.ids["viewer"], payload=ApiAccessTokenCreateRequest(
                name="只读", all_workspaces=True, workspace_ids=[], expires_in_days=7,
                scopes=["workspace:read", "project:read", "project:write", "page:read", "preview:run"]))
        await session.commit()
    headers = {"Authorization": f"Bearer {token.token}", "X-Workspace-ID": str(team.a)}
    caps = await team.viewer.get(f"/api/v1/workspaces/{team.a}/capabilities", headers=headers)
    operations = caps.json()["operations"]
    assert "project.preview" in operations
    assert not {"project.update", "page.screenshot.job.create", "page.screenshot.latest"}.intersection(operations)
    denied = await team.viewer.patch(path.replace("/api/", "/api/v1/"), json={"name": "覆盖"},
                                     headers={**headers, "Idempotency-Key": "blocked"})
    assert denied.status_code == 403
    assert (await team.owner.patch(team.url, json={"status": "archived"})).status_code == 200
    assert (await team.editor.get("/api/projects")).json()["total"] == 0
    assert (await team.viewer.get("/api/v1/workspaces", headers=headers)).json() == []
    assert (await team.owner.patch(team.url, json={"status": "active"})).status_code == 200
    assert (await team.viewer.get(path)).json()["name"] == "协作项目"

async def create_shared_page(team):
    """创建有默认项目的协作页面。"""
    project = (await team.owner.post("/api/projects", json={"name": "协作", "workspace_id": team.a})).json()
    page = await team.owner.post("/api/pages", json={"workspace_id": team.a, "project_id": project["id"],
        "title": "首页", "file_type": "vue", "page_content": "<template><div>原稿</div></template>"})
    assert page.status_code == 200, page.text
    return page.json()


async def test_revocation_fences_writes_and_shared_screenshot(team):
    """撤权截断旧请求和独占任务，保留另一人的共享截图，空间归档再终结。"""
    from app.core.exceptions import AppException
    from app.db.session import get_session_factory
    from app.models.api_mutation_job import ApiMutationJob
    from app.models.page_screenshot_job import PageScreenshotJob
    from app.services.workspace_access import require_access

    page = await create_shared_page(team)
    path = f"/api/pages/{page['id']}/screenshot-jobs"
    first = (await team.editor.post(path, json={})).json()
    again = (await team.owner.post(path, json={})).json()
    assert first["id"] == again["id"]
    uid = team.ids["editor"]
    async with get_session_factory()() as session:
        job = ApiMutationJob(workspace_id=team.a, created_by=uid, job_type="page_create",
                             job_id="revoked", payload_json={}, status="running", worker_id="old")
        session.add(job)
        await session.commit()
        job_id = job.id
        session.info["workspace_action"] = "edit"
        await require_access(session, team.a, uid, "edit")
        await session.rollback()
        assert (await team.owner.delete(team.url + f"/members/{uid}?expected_revision=1")).status_code == 204
        with pytest.raises(AppException, match="授权"):
            await session.commit()
    async with get_session_factory()() as session:
        stopped = await session.get(ApiMutationJob, job_id)
        assert stopped.status == "canceled" and stopped.worker_id is None
        shot = await session.get(PageScreenshotJob, first["id"])
        assert shot.status == "pending" and shot.requesters == [team.ids["owner"]]
    assert (await team.owner.patch(team.url, json={"status": "archived"})).status_code == 200
    async with get_session_factory()() as session:
        assert (await session.get(PageScreenshotJob, first["id"])).status == "cancelled"

async def test_ticket_cannot_survive_removal(team):
    """已有预览只允许本人续签，撤权后即使 P 未过期也不能用于换票。"""
    from app.db.session import get_session_factory
    from app.services.token_service import TokenService
    from app.services.workspace_ticket import ticket_grant, verify_ticket
    from app.core.exceptions import AppException

    uid = team.ids["editor"]
    async with get_session_factory()() as session:
        session.info["workspace_actor"] = uid
        binding = await ticket_grant(session, team.a)
        with pytest.raises(AppException):
            await verify_ticket(session, {"workspace_grant": binding}, actor=team.ids["owner"])
    token = TokenService.generate_preview_context_token(
        artifact_id="private", workspace_id=team.a, workspace_grant=binding, tenant_id=f"tenant_{uid}",
        preview_kind="project", scope_type="project", entry_descriptor={}, trace_id="test", asset_base_url="/assets")
    path = "/internal/runtime/preview-service-token"
    assert (await team.editor.post(path, json={"preview_token": token})).status_code == 200
    assert (await team.owner.delete(team.url + f"/members/{uid}?expected_revision=1")).status_code == 204
    denied = await team.editor.post(path, json={"preview_token": token})
    assert denied.status_code == 403 and denied.headers["cache-control"] == "no-store"

async def test_conflicts_are_independent_for_source_notes_and_routes(team):
    """共同基线只允许保存一次，备注独立于源码，归档也使旧路由树失效。"""
    from app.db.session import get_session_factory
    from app.core.time_utils import utc_now
    from app.models.workspace import Workspace

    page = await create_shared_page(team)
    async with get_session_factory()() as session:
        (await session.get(Workspace, team.a)).collaboration_started_at = utc_now()
        await session.commit()
    page_url = f"/api/pages/{page['id']}"
    project_url = f"/api/projects/{page['project_id']}"
    routes = project_url + "/routes"
    edit = {"page_content": "<template><div>甲</div></template>"}
    assert (await team.editor.patch(page_url, json=edit)).status_code == 409
    edit["base_version_no"] = page["current_version_no"]
    saved = await team.owner.patch(page_url, json=edit)
    assert saved.status_code == 200, saved.text
    edit["page_content"] = "<template><div>乙</div></template>"
    assert (await team.editor.patch(page_url, json=edit)).status_code == 409
    note = {"metadata_revision": page["metadata_revision"], "speaker_notes": "讲稿"}
    annotated = (await team.editor.patch(page_url, json=note)).json()
    assert annotated["current_version_no"] == saved.json()["current_version_no"]
    assert (await team.owner.patch(page_url, json=note)).status_code == 409
    assert (await team.owner.get(page_url)).json()["page_content"] == saved.json()["page_content"]
    project = (await team.owner.get(project_url)).json()
    config = {"config_revision": project["config_revision"], "name": "更名"}
    assert (await team.owner.patch(project_url, json=config)).status_code == 200
    assert (await team.editor.patch(project_url, json=config)).status_code == 409
    tree = {"routes_revision": project["routes_revision"], "routes": []}
    first = await team.editor.put(routes, json=tree)
    assert first.status_code == 200, first.text
    assert (await team.owner.put(routes, json=tree)).status_code == 409
    tree["routes_revision"] = first.json()["routes_revision"]
    assert (await team.editor.patch(page_url, json={"status": "archived"})).status_code == 200
    assert (await team.owner.put(routes, json=tree)).status_code == 409
