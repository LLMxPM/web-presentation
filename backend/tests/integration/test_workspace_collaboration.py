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
