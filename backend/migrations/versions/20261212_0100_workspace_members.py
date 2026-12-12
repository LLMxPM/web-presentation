"""文件功能：新增协作邀请、授权版本、个人访问时间与成员审计，保留既有成员身份。"""

import sqlalchemy as sa
from alembic import op

revision = "20261212_0100"
down_revision = "20261206_0100"
branch_labels = depends_on = None
dt = sa.DateTime(timezone=True)


def upgrade() -> None:
    """约束唯一所有者，拒绝有歧义的历史角色，孤立空间不自动分配所有权。"""
    conn = op.get_bind()
    invalid = conn.scalar(sa.text(
        "SELECT count(*) FROM workspace_members WHERE role NOT IN ('owner','member','viewer') "
        "OR status NOT IN ('active','archived')"
    ))
    if invalid:
        raise RuntimeError("存在未知空间成员角色或状态，请先核对历史数据。")
    for table in ("users", "workspaces"):
        op.add_column(table, sa.Column("access_version", sa.Integer(), nullable=False, server_default="1"))
    op.add_column("workspaces", sa.Column("collaboration_started_at", dt))
    with op.batch_alter_table("workspace_members") as batch:
        batch.alter_column("role", existing_type=sa.String(32), existing_nullable=False, server_default=None)
        batch.add_column(sa.Column("revision", sa.Integer(), nullable=False, server_default="1"))
        batch.add_column(sa.Column("last_opened_at", dt))
        batch.add_column(sa.Column("joined_at", dt))
    op.execute("UPDATE workspace_members SET joined_at=created_at")
    op.execute("UPDATE workspaces SET collaboration_started_at=CURRENT_TIMESTAMP WHERE id IN "
               "(SELECT workspace_id FROM workspace_members WHERE role <> 'owner' OR status <> 'active')")
    op.execute("UPDATE workspace_members SET last_opened_at=(SELECT last_opened_at FROM workspaces "
               "WHERE id=workspace_members.workspace_id AND collaboration_started_at IS NULL)")
    owner = sa.text("role='owner' AND status='active'")
    op.create_index("uq_workspace_active_owner", "workspace_members", ["workspace_id"],
                    unique=True, sqlite_where=owner, postgresql_where=owner)
    op.create_table(
        "workspace_invitations",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("workspace_id", sa.Integer(), sa.ForeignKey("workspaces.id"), nullable=False),
        sa.Column("sender_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("recipient_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("role", sa.String(32), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("created_at", dt, nullable=False),
        sa.Column("expires_at", dt, nullable=False),
        sa.Column("resolved_at", dt),
        sa.Column("accepted_membership_revision", sa.Integer()),
    )
    pending = sa.text("status='pending'")
    op.create_index("uq_workspace_pending_invitation", "workspace_invitations", ["workspace_id", "recipient_id"],
                    unique=True, sqlite_where=pending, postgresql_where=pending)
    for name in ("workspace_id", "recipient_id"):
        op.create_index("ix_invites_" + name, "workspace_invitations", [name, "status", "expires_at"])
    op.create_table(
        "workspace_membership_events",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("workspace_id", sa.Integer(), sa.ForeignKey("workspaces.id"), nullable=False),
        sa.Column("actor_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("target_id", sa.Integer(), sa.ForeignKey("users.id")),
        sa.Column("action", sa.String(40), nullable=False),
        sa.Column("before_role", sa.String(32)),
        sa.Column("after_role", sa.String(32)),
        sa.Column("invitation_id", sa.String(36)),
        sa.Column("reason", sa.String(500)),
        sa.Column("created_at", dt, nullable=False),
    )
    op.create_index("ix_member_events_workspace", "workspace_membership_events", ["workspace_id", "id"])
    op.create_index("ix_member_events_actor", "workspace_membership_events", ["actor_id", "created_at"])


def downgrade() -> None:
    """阻止旧版把非所有者视为可写成员或丢失真实协作记录。"""
    conn = op.get_bind()
    if (conn.scalar(sa.text("SELECT count(*) FROM workspace_members WHERE role <> 'owner' AND status='active'"))
            or conn.scalar(sa.text("SELECT count(*) FROM workspace_invitations"))
            or conn.scalar(sa.text("SELECT count(*) FROM workspace_membership_events"))):
        raise RuntimeError("已有协作数据，禁止直接降级，请隔离恢复升级前的备份。")
    op.drop_table("workspace_membership_events")
    op.drop_table("workspace_invitations")
    op.drop_index("uq_workspace_active_owner", table_name="workspace_members")
    with op.batch_alter_table("workspace_members") as batch:
        batch.alter_column("role", existing_type=sa.String(32), existing_nullable=False, server_default=sa.text("'owner'"))
        for field in ("joined_at", "last_opened_at", "revision"):
            batch.drop_column(field)
    op.drop_column("workspaces", "collaboration_started_at")
    for table in ("workspaces", "users"):
        op.drop_column(table, "access_version")
