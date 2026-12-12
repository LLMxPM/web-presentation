"""文件功能：封装空间成员关系、邀请查询、授权行锁和审计分页。"""

from sqlalchemy import func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.core.time_utils import utc_now
from app.db.tx import acquire_row_write_lock
from app.models.membership import MembershipEvent, WorkspaceInvitation as Invite
from app.models.user import User
from app.models.workspace import Workspace, WorkspaceMember as Member
from app.schemas.common import ListQuery, PagedResponse
from app.schemas.membership import EventItem, InvitationItem, MemberItem, Person


def person(user: User) -> Person:
    """只向空间内成员返回可识别账号所需的字段。"""
    return Person(user_id=user.id, username=user.username, display_name=user.display_name)


async def lock_access(session: AsyncSession, workspace_id: int, *user_ids: int) -> None:
    """统一按账号、空间取写锁。调用者锁内重新获取实体，避免沿用会话快照。"""
    for uid in sorted(set(user_ids)):
        await acquire_row_write_lock(session, User, uid)
    await acquire_row_write_lock(session, Workspace, workspace_id)


async def revoke_pending(session: AsyncSession, condition) -> None:
    """在归档、交接或账号禁用事务内撤销尚未处理的邀请。"""
    await session.execute(update(Invite).where(condition, Invite.status == "pending")
                          .values(status="revoked", resolved_at=utc_now()))


class MembershipRepository:
    """仅负责存储与最小投影，权限由调用域校验。"""

    def __init__(self, session: AsyncSession):
        self.session = session

    async def member(self, wid: int, uid: int) -> Member | None:
        """包含退出关系，以便重新加入时复用唯一键。"""
        return await self.session.scalar(select(Member).where(
            Member.workspace_id == wid, Member.user_id == uid,
        ).execution_options(populate_existing=True))

    async def paginate(self, stmt, query: ListQuery, project) -> PagedResponse:
        """先按授权条件计数，再按稳定顺序分页。"""
        total = await self.session.scalar(select(func.count()).select_from(stmt.order_by(None).subquery()))
        rows = await self.session.execute(stmt.offset((query.page - 1) * query.page_size).limit(query.page_size))
        return PagedResponse(items=[project(*row) for row in rows], total=total, page=query.page, page_size=query.page_size)

    async def members(self, wid: int, query: ListQuery, *, owner: bool) -> PagedResponse:
        """搜索仅限当前空间在册成员，停用状态只给所有者。"""
        stmt = select(Member, User).join(User, Member.user_id == User.id).where(
            Member.workspace_id == wid, Member.status == "active",
        )
        if query.keyword:
            pattern = f"%{query.keyword}%"
            stmt = stmt.where(or_(User.username.ilike(pattern), User.display_name.ilike(pattern)))
        return await self.paginate(stmt.order_by((Member.role == "owner").desc(), Member.id), query,
                                   lambda m, u: member_item(m, u, owner))

    async def invites(self, query: ListQuery, *, wid: int | None = None, uid: int | None = None) -> PagedResponse:
        """收件箱或所有者待处理列表不包含已失效的邀请。"""
        sender, recipient = aliased(User), aliased(User)
        stmt = (select(Invite, Workspace, sender, recipient)
                .join(Workspace, Workspace.id == Invite.workspace_id)
                .join(sender, sender.id == Invite.sender_id).join(recipient, recipient.id == Invite.recipient_id)
                .where(Invite.workspace_id == wid if wid is not None else Invite.recipient_id == uid,
                       Invite.status == "pending", Invite.expires_at > utc_now(), Workspace.deleted_at.is_(None),
                       Workspace.status == "active", sender.status == "active", recipient.status == "active")
                .order_by(Invite.created_at.desc(), Invite.id))
        return await self.paginate(stmt, query, invitation_item)

    async def events(self, wid: int, query: ListQuery) -> PagedResponse:
        """按最近提交的事件倒序，排除仅用于限流的查询计数。"""
        return await self.paginate(select(MembershipEvent).where(
            MembershipEvent.workspace_id == wid, MembershipEvent.action != "lookup",
        ).order_by(MembershipEvent.id.desc()), query, EventItem.model_validate)


def member_item(member: Member, user: User, owner: bool) -> MemberItem:
    """把用户和成员关系压缩成目录条目。"""
    return MemberItem(**person(user).model_dump(), role=member.role, revision=member.revision,
                      joined_at=member.joined_at, enabled=(user.status == "active") if owner else None)


def invitation_item(invite: Invite, space: Workspace, sender: User, recipient: User) -> InvitationItem:
    """邀请不包含空间描述、项目列表等私有内容。"""
    return InvitationItem(id=invite.id, workspace_id=space.id, workspace_name=space.name, workspace_code=space.code,
                          sender=person(sender), recipient=person(recipient), role=invite.role, status=invite.status,
                          expires_at=invite.expires_at)
