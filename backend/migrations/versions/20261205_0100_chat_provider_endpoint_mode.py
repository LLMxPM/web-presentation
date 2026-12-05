"""文件功能：为聊天供应商连接补充 endpoint_mode 与 credential_origin，并为目录同步状态补充 rule_version。

Revision ID: 20261205_0100
Revises: 20261204_0100
Create Date: 2026-12-05 13:00:00.000000
"""

from __future__ import annotations

from typing import Sequence, Union
from urllib.parse import urlsplit

import sqlalchemy as sa
from alembic import op

revision: str = "20261205_0100"
down_revision: Union[str, Sequence[str], None] = "20261204_0100"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _extract_origin(raw_url: str | None) -> str | None:
    """规范化提取 http(s) 源站，用于迁移阶段回填历史连接的 credential_origin。"""

    text = str(raw_url or "").strip()
    if not text or "{" in text or "<" in text:
        return None
    try:
        parsed = urlsplit(text)
    except ValueError:
        return None
    scheme = (parsed.scheme or "").lower()
    if scheme not in {"http", "https"} or not parsed.hostname:
        return None
    host = parsed.hostname.lower()
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"
    try:
        port = parsed.port
    except ValueError:
        return None
    if port is None or (scheme == "http" and port == 80) or (scheme == "https" and port == 443):
        return f"{scheme}://{host}"
    return f"{scheme}://{host}:{port}"


def upgrade() -> None:
    """添加地址模式、凭证源站与目录规则版本列，并回填存量供应商连接语义。"""

    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_tables = set(inspector.get_table_names())

    if "ai_chat_provider_configs" in existing_tables:
        cols = {col["name"] for col in inspector.get_columns("ai_chat_provider_configs")}
        with op.batch_alter_table("ai_chat_provider_configs") as batch_op:
            if "endpoint_mode" not in cols:
                batch_op.add_column(
                    sa.Column("endpoint_mode", sa.String(32), nullable=False, server_default="follow_default")
                )
            if "credential_origin" not in cols:
                batch_op.add_column(sa.Column("credential_origin", sa.String(255), nullable=True))

        catalog_apis: dict[str, str | None] = {}
        if "ai_chat_provider_catalog" in existing_tables:
            for row in bind.execute(sa.text("SELECT provider_key, api_url FROM ai_chat_provider_catalog")):
                catalog_apis[str(row[0])] = row[1]

        providers = bind.execute(
            sa.text("SELECT id, provider_key, base_url, api_key_ciphertext FROM ai_chat_provider_configs")
        ).fetchall()
        for row_id, provider_key, base_url, api_key_ciphertext in providers:
            cleaned_base = str(base_url or "").strip()
            if cleaned_base:
                mode = "fixed"
                next_base_url: str | None = cleaned_base
                origin = _extract_origin(cleaned_base) if api_key_ciphertext else None
            else:
                mode = "follow_default"
                next_base_url = None
                catalog_url = catalog_apis.get(str(provider_key))
                origin = _extract_origin(catalog_url) if api_key_ciphertext else None
            bind.execute(
                sa.text(
                    "UPDATE ai_chat_provider_configs "
                    "SET endpoint_mode = :mode, base_url = :base_url, credential_origin = :origin "
                    "WHERE id = :id"
                ),
                {"mode": mode, "base_url": next_base_url, "origin": origin, "id": row_id},
            )

    if "ai_model_catalog_sync_state" in existing_tables:
        sync_cols = {col["name"] for col in inspector.get_columns("ai_model_catalog_sync_state")}
        if "rule_version" not in sync_cols:
            with op.batch_alter_table("ai_model_catalog_sync_state") as batch_op:
                batch_op.add_column(sa.Column("rule_version", sa.String(64), nullable=True))


def downgrade() -> None:
    """移除地址模式、凭证源站与目录规则版本列。"""

    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_tables = set(inspector.get_table_names())

    if "ai_model_catalog_sync_state" in existing_tables:
        sync_cols = {col["name"] for col in inspector.get_columns("ai_model_catalog_sync_state")}
        if "rule_version" in sync_cols:
            with op.batch_alter_table("ai_model_catalog_sync_state") as batch_op:
                batch_op.drop_column("rule_version")

    if "ai_chat_provider_configs" in existing_tables:
        cols = {col["name"] for col in inspector.get_columns("ai_chat_provider_configs")}
        with op.batch_alter_table("ai_chat_provider_configs") as batch_op:
            if "credential_origin" in cols:
                batch_op.drop_column("credential_origin")
            if "endpoint_mode" in cols:
                batch_op.drop_column("endpoint_mode")
