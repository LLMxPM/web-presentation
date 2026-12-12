"""文件功能：集中判定工作空间动作、可见查询及不可跨成员任期复用的授权快照。"""

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AppException
from app.models.user import User
from app.models.workspace import Workspace, WorkspaceMember as Member
from app.repositories.membership_repository import lock_access

READ = ("read", "preview")
EDIT = (*READ, "edit", "agent")
ROLE_ACTIONS = {"owner": (*EDIT, "manage", "delete"), "member": (*EDIT, "leave"), "viewer": (*READ, "leave")}


def permissions(role: str, status: str) -> tuple[str, ...]:
    """归档时仅允许恢复、移除和退出，未知角色没有权限。"""
    if status == "active":
        return ROLE_ACTIONS.get(role, ())
    return ("manage",) if role == "owner" else ("leave",) if role in ROLE_ACTIONS else ()


def visible_spaces(user_id: int):
    """子查询用于列表和总数，不依赖请求是否带 workspace_id。"""
    return (select(Member.workspace_id).join(Workspace, Workspace.id == Member.workspace_id)
            .join(User, User.id == Member.user_id)
            .where(Member.user_id == user_id, Member.status == "active", Member.role.in_(ROLE_ACTIONS),
                   User.status == "active", Workspace.status == "active", Workspace.deleted_at.is_(None))
            .correlate(None))


@dataclass(frozen=True, slots=True)
class WorkspaceGrant:
    """写入、异步执行与票据共用原始发起人和版本，任何版本变化都要求重新授权。"""

    user_id: int
    workspace_id: int
    action: str
    versions: str


async def require_access(session: AsyncSession, wid: int, uid: int, action: str = "read",
                         *, lock: bool = False, archived: bool = False) -> tuple[Workspace, Member, WorkspaceGrant]:
    """以当前账号、空间和成员记录计算权限。写锁内总是从数据库刷新身份。"""
    if lock:
        await lock_access(session, wid, uid)
    space = await session.get(Workspace, wid, populate_existing=True)
    if space is None or space.deleted_at is not None:
        raise AppException(404, "WORKSPACE_NOT_FOUND", "工作空间不存在。")
    row = (await session.execute(select(Member, User.access_version).join(User, User.id == Member.user_id)
                                 .where(Member.user_id == uid, Member.workspace_id == wid,
                                        Member.status == "active", User.status == "active",
                                        Member.role.in_(ROLE_ACTIONS)).execution_options(populate_existing=True))).first()
    if not row:
        raise AppException(403, "WORKSPACE_ACCESS_DENIED", "无权访问该工作空间。")
    member, account_version = row
    if space.status != "active" and not archived:
        raise AppException(409, "WORKSPACE_ARCHIVED", "工作空间已归档。")
    if action != "summary" and action not in permissions(member.role, space.status):
        raise AppException(403, "WORKSPACE_ACTION_DENIED", "当前空间角色不允许此操作。")
    versions = f"{account_version}.{space.access_version}.{member.revision}"
    return space, member, WorkspaceGrant(uid, wid, action, versions)
