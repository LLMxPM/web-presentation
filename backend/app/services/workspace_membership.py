"""文件功能：维护成员角色、退出、移除和所有者交接，保证治理写入串行且可审计。"""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.services.workspace_revocation import revoke_jobs
from app.core.config import get_settings
from app.core.exceptions import AppException
from app.models.membership import MembershipEvent, WorkspaceInvitation as Invite
from app.models.user import User
from app.models.workspace import Workspace, WorkspaceMember as Member
from app.repositories.membership_repository import MembershipRepository, lock_access, member_item, revoke_pending
from app.schemas.membership import MemberItem, Recovery, RecoveryItem, Transfer
from app.services.workspace_access import require_access


def check_enabled() -> None:
    """关闭协作时仅保留查询和减权路径。"""
    if not get_settings().workspace_collaboration_enabled:
        raise AppException(403, "COLLABORATION_DISABLED", "当前部署未开启空间协作。")


def check_revision(member: Member | None, expected: int) -> Member:
    """迟到的操作不能修改已退出、重新加入或改过角色的成员。"""
    if member is None or member.status != "active" or member.revision != expected:
        raise AppException(409, "MEMBERSHIP_CONFLICT", "成员状态已变化，请刷新列表。")
    return member


def change(member: Member, actor: int, role: str | None) -> None:
    """移除只停用关系，署名和历史版本不受影响。"""
    member.updated_by = actor
    member.revision += 1
    if role is None:
        member.status = "archived"
        member.last_opened_at = None
    else:
        member.role = role


class MembershipService:
    """所有者的正常交接与平台管理员的受限恢复共用同一写路径。"""

    def __init__(self, session: AsyncSession, actor: int):
        self.session = session
        self.actor = actor
        self.repo = MembershipRepository(session)

    def event(self, wid: int, action: str, target: int | None = None, **fields) -> None:
        """与业务修改一并落库，不记录私人内容。"""
        self.session.add(MembershipEvent(workspace_id=wid, action=action, actor_id=self.actor,
                                         target_id=target, **fields))

    async def modify(self, wid: int, uid: int, revision: int, role: str | None) -> MemberItem | None:
        """自行退出只允许非所有者，修改其他关系仅限空间所有者。"""
        await lock_access(self.session, wid, self.actor, uid)
        leaving = uid == self.actor and role is None
        await require_access(self.session, wid, self.actor, "summary" if leaving else "manage", archived=role is None)
        member = check_revision(await self.repo.member(wid, uid), revision)
        if member.role == "owner":
            raise AppException(409, "OWNERSHIP_TRANSFER_REQUIRED", "请先转让所有权。")
        target = await self.session.get(User, uid, populate_existing=True)
        if role == "member":
            check_enabled()
            if target.status != "active":
                raise AppException(409, "MEMBERSHIP_CONFLICT", "账号已停用。")
        if member.role != role:
            self.event(wid, "role" if role else "leave" if leaving else "remove", uid,
                       before_role=member.role, after_role=role)
            await revoke_jobs(self.session, wid=wid, uid=uid)
            change(member, self.actor, role)
            await self.session.commit()
        return member_item(member, target, True) if role else None

    async def transfer(self, wid: int, payload: Transfer) -> None:
        """锁内核对两方版本，降级旧所有者后再提升新所有者，任何失败整体回滚。"""
        check_enabled()
        recovery = isinstance(payload, Recovery)
        uid = payload.owner_user_id if recovery else self.actor
        target = payload.target_user_id
        await lock_access(self.session, wid, self.actor, uid, target)
        if recovery:
            actor = await self.session.get(User, self.actor, populate_existing=True)
            previous = await self.session.get(User, uid, populate_existing=True)
            space = await self.session.get(Workspace, wid, populate_existing=True)
            if (actor.role != "platform_admin" or actor.status != "active" or not previous
                    or previous.status == "active" or not space or space.deleted_at is not None):
                raise AppException(403, "WORKSPACE_ACTION_DENIED", "不符合应急交接条件。")
        else:
            await require_access(self.session, wid, uid, "manage")
        old = check_revision(await self.repo.member(wid, uid), payload.owner_revision)
        new = check_revision(await self.repo.member(wid, target), payload.target_revision)
        user = await self.session.get(User, target, populate_existing=True)
        if old.role != "owner" or new.role != "member" or user.status != "active":
            raise AppException(409, "INVALID_TRANSFER_TARGET", "仅能转让给在册且启用的编辑者。")
        for affected in sorted((uid, target)):
            await revoke_jobs(self.session, wid=wid, uid=affected)
        change(old, self.actor, None if recovery else "member")
        await self.session.flush()
        change(new, self.actor, "owner")
        await revoke_pending(self.session, Invite.workspace_id == wid)
        self.event(wid, "owner_removed" if recovery else "owner_demoted", uid,
                   before_role="owner", after_role=None if recovery else "member")
        self.event(wid, "recover" if recovery else "transfer", target, before_role="member",
                   after_role="owner", reason=payload.reason if recovery else None)
        await self.session.commit()

    async def recoverable(self, uid: int) -> list[RecoveryItem]:
        """平台管理员只能查看停用所有者与可交接成员的最小摘要。"""
        previous = await self.session.get(User, uid)
        if not previous or previous.status == "active":
            raise AppException(409, "OWNER_NOT_DISABLED", "仅允许交接停用账号的空间。")
        rows = await self.session.execute(select(Workspace, Member.revision).join(Member)
                                          .where(Member.user_id == uid, Member.status == "active",
                                                 Member.role == "owner", Workspace.deleted_at.is_(None)))
        items = []
        for space, revision in rows:
            candidates = await self.session.execute(select(Member, User).join(User)
                .where(Member.workspace_id == space.id, Member.status == "active", Member.role == "member",
                       User.status == "active"))
            items.append(RecoveryItem(workspace_id=space.id, name=space.name, owner_revision=revision,
                                      candidates=[member_item(m, u, True) for m, u in candidates]))
        return items
