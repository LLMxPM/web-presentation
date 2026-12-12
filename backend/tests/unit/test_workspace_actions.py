"""文件功能：检查 Cookie 内容操作分类和外部能力不会把候选执行当成普通读取。"""

from fastapi.routing import APIRoute

from app.api import router
from app.api.workspace_actions import CONTENT_MODULES, EDIT_COMMANDS, PREVIEWS, action_for
from app.core.external_operations import OPERATION_REGISTRY


def test_workspace_actions_cover_content_routers():
    """检查各路由本体，包含 OpenAPI 中省略的 HEAD 和同一函数多个别名。"""
    found = set()
    for name in CONTENT_MODULES:
        module = getattr(router, name)
        for api in vars(module).values():
            if not hasattr(api, "routes") or isinstance(api, type):
                continue
            for route in api.routes:
                if not isinstance(route, APIRoute):
                    continue
                for method in route.methods:
                    action = action_for(name, route.endpoint.__name__, method)
                    found.add(route.endpoint.__name__)
                    if method not in ("HEAD", "GET"):
                        assert action != "read"
    assert not (EDIT_COMMANDS | PREVIEWS) - found
    assert OPERATION_REGISTRY["page.screenshot.latest"].workspace_action == "edit"
    assert OPERATION_REGISTRY["page.screenshot.content"].workspace_action == "read"
    assert OPERATION_REGISTRY["validate.entity"].workspace_action == "edit"
