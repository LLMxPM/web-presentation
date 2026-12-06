"""文件功能：将存量受保护 Vue 页面当前版本的静态资源 helper 调用回填到页面资源索引表。

Revision ID: 20261206_0100
Revises: 20261205_0100
Create Date: 2026-12-06 16:50:00.000000
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261206_0100"
down_revision: Union[str, Sequence[str], None] = "20261205_0100"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_BATCH_SIZE = 500
_HELPER_COMPONENT_NAME = "AssetHelper"
_HELPER_RESOURCE_ATTR = "name"
_RESOURCE_NAME_MAX_LENGTH = 255

_STATIC_ASSET_CALL_PATTERN = re.compile(
    r"\b(?:useAssetSrc|useAssetBackground|resolveResourcePath|useIcon)\s*\("
    r"\s*(?:'(?P<single>(?:\\.|[^'\\])*)'|\"(?P<double>(?:\\.|[^\"\\])*)\")",
    flags=re.DOTALL,
)


def _unescape_literal_body(body: str) -> str:
    """反转义简单 JS 字符串字面量正文，与 ResourceReferenceParser 口径保持一致。"""

    return body.replace(r"\\", "\\").replace(r"\'", "'").replace(r'\"', '"')


def _collect_static_asset_call_names(source: str | None) -> list[str]:
    """从 Vue 源码中提取静态资源 helper 调用的字符串参数并保序去重。"""

    names: list[str] = []
    seen: set[str] = set()
    for match in _STATIC_ASSET_CALL_PATTERN.finditer(source or ""):
        raw_value = match.group("single") or match.group("double") or ""
        normalized = _unescape_literal_body(raw_value).strip()
        if not normalized or len(normalized) > _RESOURCE_NAME_MAX_LENGTH or normalized in seen:
            continue
        seen.add(normalized)
        names.append(normalized)
    return names


def upgrade() -> None:
    """扫描未软删受保护页面（含归档页）的当前版本，幂等补齐 AssetHelper 资源索引行。"""

    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_tables = set(inspector.get_table_names())
    required_tables = {
        "pages",
        "page_versions",
        "projects",
        "page_version_component_resources",
    }
    if not required_tables <= existing_tables:
        return

    projects = sa.table(
        "projects",
        sa.column("id", sa.Integer()),
        sa.column("deleted_at", sa.DateTime(timezone=True)),
    )
    pages = sa.table(
        "pages",
        sa.column("id", sa.Integer()),
        sa.column("project_id", sa.Integer()),
        sa.column("current_version_no", sa.Integer()),
        sa.column("file_type", sa.String()),
        sa.column("deleted_at", sa.DateTime(timezone=True)),
    )
    page_versions = sa.table(
        "page_versions",
        sa.column("id", sa.Integer()),
        sa.column("page_id", sa.Integer()),
        sa.column("version_no", sa.Integer()),
        sa.column("content", sa.Text()),
    )
    resources = sa.table(
        "page_version_component_resources",
        sa.column("project_id", sa.Integer()),
        sa.column("page_id", sa.Integer()),
        sa.column("page_version_id", sa.Integer()),
        sa.column("component_name", sa.String()),
        sa.column("resource_attr", sa.String()),
        sa.column("resource_name", sa.String()),
    )

    candidate_rows = bind.execute(
        sa.select(
            pages.c.id.label("page_id"),
            pages.c.project_id.label("project_id"),
            page_versions.c.id.label("page_version_id"),
            page_versions.c.content.label("content"),
        )
        .select_from(
            pages.join(page_versions, page_versions.c.page_id == pages.c.id).outerjoin(
                projects,
                pages.c.project_id == projects.c.id,
            )
        )
        .where(pages.c.deleted_at.is_(None))
        .where(sa.or_(pages.c.project_id.is_(None), projects.c.deleted_at.is_(None)))
        .where(page_versions.c.version_no == pages.c.current_version_no)
        .where(pages.c.file_type == "vue")
        .order_by(pages.c.id.asc())
    ).mappings().all()

    if not candidate_rows:
        return

    version_ids = [int(row["page_version_id"]) for row in candidate_rows]
    existing_helper_keys: set[tuple[int, str]] = set()
    for start in range(0, len(version_ids), _BATCH_SIZE):
        batch_ids = version_ids[start : start + _BATCH_SIZE]
        existing_rows = bind.execute(
            sa.select(
                resources.c.page_version_id,
                resources.c.resource_name,
            )
            .where(resources.c.page_version_id.in_(batch_ids))
            .where(resources.c.component_name == _HELPER_COMPONENT_NAME)
            .where(resources.c.resource_attr == _HELPER_RESOURCE_ATTR)
        ).all()
        for version_id, resource_name in existing_rows:
            existing_helper_keys.add((int(version_id), str(resource_name)))

    rows_to_insert: list[dict[str, object]] = []
    for row in candidate_rows:
        page_version_id = int(row["page_version_id"])
        page_id = int(row["page_id"])
        project_id = int(row["project_id"]) if row["project_id"] is not None else None
        for resource_name in _collect_static_asset_call_names(row["content"]):
            key = (page_version_id, resource_name)
            if key in existing_helper_keys:
                continue
            existing_helper_keys.add(key)
            rows_to_insert.append(
                {
                    "project_id": project_id,
                    "page_id": page_id,
                    "page_version_id": page_version_id,
                    "component_name": _HELPER_COMPONENT_NAME,
                    "resource_attr": _HELPER_RESOURCE_ATTR,
                    "resource_name": resource_name,
                }
            )

    for start in range(0, len(rows_to_insert), _BATCH_SIZE):
        bind.execute(resources.insert(), rows_to_insert[start : start + _BATCH_SIZE])


def downgrade() -> None:
    """已回填的 AssetHelper 索引行与既有查询/构建口径完全兼容，降级不删除业务索引数据。"""

    return None
