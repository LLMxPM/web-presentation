"""文件功能：把预览与构建票据绑定到原始成员任期，并在每次联网回源时重新检查。"""

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AppException
from app.services.workspace_access import WorkspaceGrant, require_access, verify_grant


async def ticket_grant(session: AsyncSession, workspace_id: int) -> dict:
    """只有无登录请求上下文的内部渲染调用可以创建服务快照。"""
    info = getattr(session, "info", None)
    if not isinstance(info, dict) or "workspace_actor" not in info:
        return {"kind": "service"}
    uid = info["workspace_actor"]
    original = info.get("workspace_grants", {}).get((uid, workspace_id))
    if not original:
        _, _, original = await require_access(session, workspace_id, uid, "preview")
    await verify_grant(session, original)
    return {"kind": "member", "user_id": uid, "workspace_id": workspace_id, "versions": original.versions}


async def verify_ticket(session: AsyncSession, claims: dict, *, actor: int | None = None) -> None:
    """只接受签名内明确区分的服务或成员票据。续签和释放另外检查原发起人。"""
    binding = claims.get("workspace_grant") or {}
    if binding.get("kind") == "service" and actor is None:
        return
    uid, wid = binding.get("user_id"), binding.get("workspace_id")
    if (binding.get("kind") != "member" or not uid or not wid or not binding.get("versions")
            or (actor is not None and actor != uid) or str(claims.get("workspace_id", wid)) != str(wid)):
        raise AppException(403, "WORKSPACE_ACCESS_CHANGED", "预览或构建授权已失效。", headers={"Cache-Control": "no-store"})
    try:
        await verify_grant(session, WorkspaceGrant(uid, wid, "preview", binding["versions"]))
    except AppException as exc:
        raise AppException(403, exc.code, exc.detail, headers={"Cache-Control": "no-store"}) from exc
