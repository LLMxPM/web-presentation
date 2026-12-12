"""文件功能：处理完整用户名核对、邀请限流和收件人原子接受、拒绝、撤回。"""

from datetime import timedelta

from sqlalchemy import func, or_, select

from app.core.exceptions import AppException
from app.core.time_utils import utc_now
from app.models.membership import MembershipEvent as Event, WorkspaceInvitation as Invite
from app.models.user import User
from app.models.workspace import WorkspaceMember as Member
from app.repositories.membership_repository import invitation_item, lock_access, person
from app.schemas.membership import InvitationCreate, InvitationItem, Person
from app.services.workspace_access import require_access
from app.services.workspace_membership import MembershipService, check_enabled


def missing() -> AppException:
    """对陌生邀请不披露目标或处理状态。"""
    return AppException(404, "INVITATION_NOT_FOUND", "邀请不存在。")


class InvitationService(MembershipService):
    """按空间行和账号行串行处理，避免旧的邀请覆盖新一轮成员关系。"""

    async def target(self, wid: int, username: str, expected: int | None = None) -> Person:
        """限制每分钟查询量，仅允许精确匹配，失败也占用额度。"""
        check_enabled()
        await lock_access(self.session, wid, self.actor, expected or self.actor)
        await require_access(self.session, wid, self.actor, "manage")
        count = await self.session.scalar(select(func.count(Event.id)).where(
            or_(Event.actor_id == self.actor, Event.workspace_id == wid), Event.action == "lookup",
            Event.created_at > utc_now() - timedelta(minutes=1)))
        if count >= 30:
            raise AppException(429, "INVITATION_RATE_LIMIT", "查询频繁，请稍后再试。")
        self.event(wid, "lookup")
        user = await self.session.scalar(select(User).where(User.username == username, User.status == "active"))
        if not user or expected != user.id:
            await self.session.commit()
            if not user:
                raise AppException(404, "INVITEE_UNAVAILABLE", "该账号不可邀请。")
            if expected is not None:
                raise AppException(409, "INVITEE_CHANGED", "请重新核对账号。")
        return person(user)

    async def send(self, wid: int, payload: InvitationCreate) -> InvitationItem:
        """邀请固定收件人，不创建成员行。过期项在同一事务内先结束。"""
        uid = payload.expected_user_id
        await self.target(wid, payload.username, uid)
        space, _, _ = await require_access(self.session, wid, self.actor, "manage")
        member = await self.repo.member(wid, uid)
        if member and member.status == "active":
            await self.session.commit()
            raise AppException(409, "ALREADY_MEMBER", "该账号已在空间内。")
        now = utc_now()
        existing = await self.session.scalar(select(Invite).where(
            Invite.workspace_id == wid, Invite.recipient_id == uid, Invite.status == "pending"))
        if existing:
            if existing.expires_at > now:
                await self.session.commit()
                raise AppException(409, "INVITATION_PENDING", "已有待处理邀请，请先撤回。")
            existing.status, existing.resolved_at = "expired", now
            await self.session.flush()
        item = Invite(workspace_id=wid, recipient_id=uid, sender_id=self.actor, role=payload.role,
                      expires_at=now + timedelta(days=7))
        self.session.add(item)
        await self.session.flush()
        self.event(wid, "invite", uid, after_role=payload.role, invitation_id=item.id)
        result = invitation_item(item, space, await self.session.get(User, self.actor), await self.session.get(User, uid))
        await self.session.commit()
        return result

    async def resolve(self, iid: str, status: str, wid: int | None = None) -> int:
        """只允许邀请所有者撤回、收件人接受或拒绝，竞争时仅首个决定生效。"""
        if status == "accepted":
            check_enabled()
        item = await self.session.get(Invite, iid)
        if (not item or (wid is not None and item.workspace_id != wid)
                or (wid is None and item.recipient_id != self.actor)):
            raise missing()
        wid = item.workspace_id
        await lock_access(self.session, wid, self.actor, item.sender_id, item.recipient_id)
        await self.session.refresh(item)
        uid = item.recipient_id
        if status == "revoked":
            await require_access(self.session, wid, self.actor, "manage")
        member = await self.repo.member(wid, uid)
        if item.status != "pending":
            if (status == item.status == "accepted" and member and member.status == "active"
                    and item.accepted_membership_revision == member.revision):
                return wid
            raise AppException(409, "INVITATION_CLOSED", "邀请已经处理。")
        now = utc_now()
        if item.expires_at <= now:
            item.status, item.resolved_at = "expired", now
            await self.session.commit()
            raise AppException(410, "INVITATION_EXPIRED", "邀请已过期。")
        if status == "accepted":
            space, _, _ = await require_access(self.session, wid, item.sender_id, "manage")
            user = await self.session.get(User, uid, populate_existing=True)
            if not user or user.status != "active" or item.role not in ("viewer", "member"):
                raise missing()
            if member and member.status == "active":
                raise AppException(409, "ALREADY_MEMBER", "该账号已在空间内。")
            if not member:
                member = Member(workspace_id=wid, user_id=uid, created_by=self.actor, revision=1)
                self.session.add(member)
            else:
                member.revision += 1
            member.role, member.status, member.updated_by = item.role, "active", self.actor
            member.joined_at, member.last_opened_at = now, None
            item.accepted_membership_revision = member.revision
            space.collaboration_started_at = space.collaboration_started_at or now
        item.status, item.resolved_at = status, now
        self.event(wid, status, uid, invitation_id=iid, after_role=item.role if status == "accepted" else None)
        await self.session.commit()
        return wid
