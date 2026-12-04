"""文件功能：清空 AI 运行态与模型配置并瘦身聊天模型及供应商表结构。

Revision ID: 20261204_0100
Revises: 20261101_0100
Create Date: 2026-12-04 19:30:00.000000
"""

from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "20261204_0100"
down_revision: Union[str, Sequence[str], None] = "20261101_0100"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TABLES_IN_DELETE_ORDER = (
    "ai_component_mutation_tasks",
    "ai_agent_external_tasks",
    "ai_agent_external_batches",
    "ai_image_generation_jobs",
    "ai_page_mutation_jobs",
    "ai_page_mutation_batches",
    "ai_agent_requirements",
    "ai_agent_tool_calls",
    "ai_agent_messages",
    "ai_agent_run_events",
    "ai_agent_runs",
    "ai_agent_sessions",
    "ai_agent_image_attachments",
    "ai_image_slot_bindings",
    "ai_image_model_configs",
    "ai_image_provider_configs",
    "ai_chat_slot_bindings",
    "ai_chat_model_configs",
    "ai_chat_provider_configs",
)


def upgrade() -> None:
    """按外键顺序清空 AI 运行态与模型配置，并重建瘦身后的聊天表。"""

    existing_tables = set(sa.inspect(op.get_bind()).get_table_names())
    for table in TABLES_IN_DELETE_ORDER:
        if table in existing_tables:
            op.execute(sa.text(f"DELETE FROM {table}"))

    for table in ("ai_chat_slot_bindings", "ai_chat_model_configs", "ai_chat_provider_configs"):
        if table in existing_tables:
            op.drop_table(table)

    _create_streamlined_chat_tables()


def downgrade() -> None:
    """回退为瘦身前的聊天表空表结构；历史数据不恢复。"""

    existing_tables = set(sa.inspect(op.get_bind()).get_table_names())
    for table in TABLES_IN_DELETE_ORDER:
        if table in existing_tables:
            op.execute(sa.text(f"DELETE FROM {table}"))

    for table in ("ai_chat_slot_bindings", "ai_chat_model_configs", "ai_chat_provider_configs"):
        if table in existing_tables:
            op.drop_table(table)

    _create_previous_chat_tables()


def _timestamps() -> list[sa.Column]:
    """返回统一时间戳列。"""

    return [
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    ]


def _audit() -> list[sa.Column]:
    """返回统一审计列。"""

    return [sa.Column("created_by", sa.Integer(), nullable=True), sa.Column("updated_by", sa.Integer(), nullable=True)]


def _create_streamlined_chat_tables() -> None:
    """创建瘦身后的聊天供应商、模型与槽位绑定表。"""

    op.create_table(
        "ai_chat_provider_configs",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("scope", sa.String(32), nullable=False),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column(
            "provider_key",
            sa.String(128),
            sa.ForeignKey("ai_chat_provider_catalog.provider_key"),
            nullable=False,
        ),
        sa.Column("protocol_key", sa.String(64), nullable=False),
        sa.Column("base_url", sa.Text(), nullable=True),
        sa.Column("api_key_ciphertext", sa.Text(), nullable=True),
        sa.Column("status", sa.String(32), nullable=False),
        *_audit(),
        *_timestamps(),
    )
    for column in ("user_id", "scope", "provider_key", "protocol_key", "status"):
        op.create_index(f"ix_ai_chat_provider_configs_{column}", "ai_chat_provider_configs", [column])

    op.create_table(
        "ai_chat_model_configs",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("scope", sa.String(32), nullable=False),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("provider_config_id", sa.Integer(), sa.ForeignKey("ai_chat_provider_configs.id"), nullable=False),
        sa.Column("model_id", sa.String(255), nullable=False),
        sa.Column("protocol_key", sa.String(64), nullable=False),
        sa.Column("advanced_config_json", sa.JSON(), nullable=False),
        sa.Column("capability_override_json", sa.JSON(), nullable=False),
        sa.Column("catalog_version", sa.String(64), nullable=True),
        sa.Column("status", sa.String(32), nullable=False),
        *_audit(),
        *_timestamps(),
    )
    for column in ("user_id", "scope", "provider_config_id", "protocol_key", "status"):
        op.create_index(f"ix_ai_chat_model_configs_{column}", "ai_chat_model_configs", [column])

    op.create_table(
        "ai_chat_slot_bindings",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("scope", sa.String(32), nullable=False),
        sa.Column("slot", sa.String(64), nullable=False),
        sa.Column("model_config_id", sa.Integer(), sa.ForeignKey("ai_chat_model_configs.id"), nullable=True),
        *_audit(),
        *_timestamps(),
    )
    for column in ("user_id", "scope", "model_config_id"):
        op.create_index(f"ix_ai_chat_slot_bindings_{column}", "ai_chat_slot_bindings", [column])
    op.create_index(
        "uq_ai_chat_slot_bindings_personal_user_slot",
        "ai_chat_slot_bindings",
        ["user_id", "slot"],
        unique=True,
        sqlite_where=sa.text("scope = 'personal'"),
        postgresql_where=sa.text("scope = 'personal'"),
    )
    op.create_index(
        "uq_ai_chat_slot_bindings_global_slot",
        "ai_chat_slot_bindings",
        ["slot"],
        unique=True,
        sqlite_where=sa.text("scope = 'global'"),
        postgresql_where=sa.text("scope = 'global'"),
    )


def _create_previous_chat_tables() -> None:
    """重建瘦身前的旧聊天模型表结构（仅用于降级兼容）。"""

    op.create_table(
        "ai_chat_provider_configs",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("scope", sa.String(32), nullable=False),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("provider_key", sa.String(64), nullable=False),
        sa.Column(
            "catalog_provider_key",
            sa.String(128),
            sa.ForeignKey("ai_chat_provider_catalog.provider_key"),
            nullable=True,
        ),
        sa.Column("protocol_key", sa.String(64), nullable=False),
        sa.Column("base_url", sa.Text(), nullable=True),
        sa.Column("api_key_ciphertext", sa.Text(), nullable=True),
        sa.Column("status", sa.String(32), nullable=False),
        *_audit(),
        *_timestamps(),
    )
    for column in ("user_id", "scope", "provider_key", "catalog_provider_key", "protocol_key", "status"):
        op.create_index(f"ix_ai_chat_provider_configs_{column}", "ai_chat_provider_configs", [column])

    op.create_table(
        "ai_chat_model_configs",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("scope", sa.String(32), nullable=False),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("provider_config_id", sa.Integer(), sa.ForeignKey("ai_chat_provider_configs.id"), nullable=False),
        sa.Column("model_id", sa.String(255), nullable=False),
        sa.Column("protocol_key", sa.String(64), nullable=False, server_default="openai_compatible_chat"),
        sa.Column("model_type", sa.String(32), nullable=False, server_default="chat"),
        sa.Column("supports_image_input", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("context_window_tokens", sa.Integer(), nullable=False, server_default="200000"),
        sa.Column("history_token_ratio", sa.Float(), nullable=False, server_default="1"),
        sa.Column("advanced_config_json", sa.JSON(), nullable=False),
        sa.Column("model_capability_json", sa.JSON(), nullable=False),
        sa.Column("capability_override_json", sa.JSON(), nullable=False),
        sa.Column("catalog_provider_key", sa.String(128), nullable=True),
        sa.Column("catalog_version", sa.String(64), nullable=True),
        sa.Column("status", sa.String(32), nullable=False),
        *_audit(),
        *_timestamps(),
    )
    for column in ("user_id", "scope", "provider_config_id", "protocol_key", "model_type", "catalog_provider_key", "status"):
        op.create_index(f"ix_ai_chat_model_configs_{column}", "ai_chat_model_configs", [column])

    op.create_table(
        "ai_chat_slot_bindings",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("scope", sa.String(32), nullable=False),
        sa.Column("slot", sa.String(64), nullable=False),
        sa.Column("llm_config_id", sa.Integer(), sa.ForeignKey("ai_chat_model_configs.id"), nullable=True),
        *_audit(),
        *_timestamps(),
    )
    for column in ("user_id", "scope", "llm_config_id"):
        op.create_index(f"ix_ai_chat_slot_bindings_{column}", "ai_chat_slot_bindings", [column])
    op.create_index(
        "uq_ai_chat_slot_bindings_personal_user_slot",
        "ai_chat_slot_bindings",
        ["user_id", "slot"],
        unique=True,
        sqlite_where=sa.text("scope = 'personal'"),
        postgresql_where=sa.text("scope = 'personal'"),
    )
    op.create_index(
        "uq_ai_chat_slot_bindings_global_slot",
        "ai_chat_slot_bindings",
        ["slot"],
        unique=True,
        sqlite_where=sa.text("scope = 'global'"),
        postgresql_where=sa.text("scope = 'global'"),
    )
