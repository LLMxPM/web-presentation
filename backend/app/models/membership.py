"""文件功能：保存定向空间邀请和只追加的成员治理记录。"""

from datetime import datetime
from uuid import uuid4

from sqlalchemy import ForeignKey, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.time_utils import utc_now
from app.db.base import Base
from app.db.indexes import partial_index
from app.db.types import UTCDateTime


class WorkspaceInvitation(Base):
    """邀请和成员分表，接受前不产生任何资源授权。"""

    __tablename__ = "workspace_invitations"
    __table_args__ = (
        partial_index("uq_workspace_pending_invitation", ("workspace_id", "recipient_id"), "status='pending'", unique=True),
        Index("ix_invites_workspace_id", "workspace_id", "status", "expires_at"),
        Index("ix_invites_recipient_id", "recipient_id", "status", "expires_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    workspace_id: Mapped[int] = mapped_column(ForeignKey("workspaces.id"))
    sender_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    recipient_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    role: Mapped[str] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(24), default="pending")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utc_now)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime())
    resolved_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    accepted_membership_revision: Mapped[int | None]


class MembershipEvent(Base):
    """变更与治理事件同事务提交，日志不保存凭据或查询原文。"""

    __tablename__ = "workspace_membership_events"
    __table_args__ = (
        Index("ix_member_events_workspace", "workspace_id", "id"),
        Index("ix_member_events_actor", "actor_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    workspace_id: Mapped[int] = mapped_column(ForeignKey("workspaces.id"))
    actor_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    target_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    action: Mapped[str] = mapped_column(String(40))
    before_role: Mapped[str | None] = mapped_column(String(32))
    after_role: Mapped[str | None] = mapped_column(String(32))
    invitation_id: Mapped[str | None] = mapped_column(String(36))
    reason: Mapped[str | None] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utc_now)
