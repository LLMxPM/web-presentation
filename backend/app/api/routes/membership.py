"""文件功能：提供 Cookie 登录的成员、站内邀请和应急交接 API，不向外部令牌开放。"""

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_current_user, get_list_query, require_platform_admin
from app.db.retry import run_with_write_retry
from app.db.session import get_db_session
from app.schemas.common import ListQuery, PagedResponse
from app.schemas.membership import (
    EventItem, InvitationCreate, InvitationItem, MemberItem, Person, Recovery, RecoveryItem,
    RoleChange, TargetQuery, Transfer,
)
from app.schemas.workspace import WorkspaceItem
from app.services.auth_service import AuthContext
from app.services.workspace_access import require_access
from app.services.workspace_invitations import InvitationService
from app.services.workspace_service import WorkspaceService

router = APIRouter()
Session = Annotated[AsyncSession, Depends(get_db_session)]
Current = Annotated[AuthContext, Depends(get_current_user)]
Admin = Annotated[AuthContext, Depends(require_platform_admin)]
Page = Annotated[ListQuery, Depends(get_list_query)]


def membership(session: Session, current: Current) -> InvitationService:
    """只从登录态获取操作者。"""
    return InvitationService(session, current.user.id)


Service = Annotated[InvitationService, Depends(membership)]


async def write(service: InvitationService, operation, *args):
    """复用数据库退避策略，领域冲突直接交给调用方。"""
    return await run_with_write_retry(lambda _: operation(*args), session=service.session, backoff_delays=(0.02, 0.06))


@router.get("/workspaces/{workspace_id}/members", response_model=PagedResponse[MemberItem])
async def members(workspace_id: int, service: Service, query: Page):
    """在册成员可查看目录，空间归档后只允许所有者清退。"""
    space, me, _ = await require_access(service.session, workspace_id, service.actor, "summary", archived=True)
    if space.status != "active":
        await require_access(service.session, workspace_id, service.actor, "manage", archived=True)
    return await service.repo.members(workspace_id, query, owner=me.role == "owner")


@router.post("/workspaces/{workspace_id}/invitation-target")
async def lookup(workspace_id: int, payload: TargetQuery, service: Service, response: Response) -> Person:
    """定向核对待邀请账号。"""
    response.headers["Cache-Control"] = "no-store"
    return await write(service, service.target, workspace_id, payload.username)


@router.post("/workspaces/{workspace_id}/invitations", status_code=201)
async def send(workspace_id: int, payload: InvitationCreate, service: Service) -> InvitationItem:
    """向已核对的账号发出站内邀请。"""
    return await write(service, service.send, workspace_id, payload)


@router.get("/workspaces/{workspace_id}/invitations", response_model=PagedResponse[InvitationItem])
async def outbox(workspace_id: int, query: Page, service: Service):
    """列出本空间尚未处理的邀请。"""
    await require_access(service.session, workspace_id, service.actor, "manage")
    return await service.repo.invites(query, wid=workspace_id)


@router.delete("/workspaces/{workspace_id}/invitations/{iid}", status_code=204)
async def withdraw(workspace_id: int, iid: str, service: Service):
    """所有者撤回本空间邀请。"""
    await write(service, service.resolve, iid, "revoked", workspace_id)


@router.get("/me/workspace-invitations", response_model=PagedResponse[InvitationItem])
async def inbox(query: Page, service: Service):
    """个人收件箱不依赖已有空间。"""
    return await service.repo.invites(query, uid=service.actor)


@router.post("/me/workspace-invitations/{iid}/accept")
async def accept(iid: str, service: Service) -> WorkspaceItem:
    """原子加入并返回新身份下的空间投影。"""
    wid = await write(service, service.resolve, iid, "accepted")
    return await WorkspaceService(service.session).get(wid, user_id=service.actor)


@router.post("/me/workspace-invitations/{iid}/decline", status_code=204)
async def decline(iid: str, service: Service):
    """收件人拒绝邀请。"""
    await write(service, service.resolve, iid, "declined")


@router.patch("/workspaces/{workspace_id}/members/{uid}")
async def change_role(workspace_id: int, uid: int, payload: RoleChange, service: Service) -> MemberItem:
    """在编辑与只读间调整角色。"""
    return await write(service, service.modify, workspace_id, uid, payload.expected_revision, payload.role)


@router.delete("/workspaces/{workspace_id}/members/{uid}", status_code=204)
async def remove(workspace_id: int, uid: int, service: Service, expected_revision: int = Query(gt=0)):
    """所有者移除成员。"""
    await write(service, service.modify, workspace_id, uid, expected_revision, None)


@router.delete("/workspaces/{workspace_id}/membership", status_code=204)
async def leave(workspace_id: int, service: Service, expected_revision: int = Query(gt=0)):
    """本人退出，工作成果保留。"""
    await write(service, service.modify, workspace_id, service.actor, expected_revision, None)


@router.post("/workspaces/{workspace_id}/transfer-ownership")
async def transfer(workspace_id: int, payload: Transfer, service: Service) -> WorkspaceItem:
    """所有者确认后交接给现有编辑者。"""
    await write(service, service.transfer, workspace_id, payload)
    return await WorkspaceService(service.session).get(workspace_id, user_id=service.actor)


@router.get("/workspaces/{workspace_id}/membership-events", response_model=PagedResponse[EventItem])
async def events(workspace_id: int, query: Page, service: Service):
    """所有者查看本空间治理记录。"""
    await require_access(service.session, workspace_id, service.actor, "manage", archived=True)
    return await service.repo.events(workspace_id, query)


@router.get("/admin/users/{uid}/owned-workspaces")
async def recovery_list(uid: int, admin: Admin, service: Service) -> list[RecoveryItem]:
    """仅限平台管理员选择停用账号的合法接任者。"""
    return await service.recoverable(uid)


@router.post("/admin/workspaces/{workspace_id}/recover-ownership", status_code=204)
async def recover(workspace_id: int, payload: Recovery, admin: Admin, service: Service):
    """管理员只负责交接，不自动加入空间。"""
    await write(service, service.transfer, workspace_id, payload)
