"""文件功能：验证 Alembic 数据迁移 20261206_0100 的受保护页范围、解析一致性与幂等性。"""

from __future__ import annotations

import importlib.util
from datetime import UTC, datetime
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations

from app.services.resource_reference_parser import ResourceReferenceParser


def _load_migration_module():
    """独立加载目标迁移模块，避免污染 Alembic 全局上下文。"""

    path = Path(__file__).resolve().parents[2] / "migrations/versions/20261206_0100_backfill_page_asset_helper_index.py"
    spec = importlib.util.spec_from_file_location("page_asset_helper_index_migration", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def migration_database():
    """创建仅含迁移所需四张表与唯一约束的内存 SQLite 库。"""

    migration = _load_migration_module()
    metadata = sa.MetaData()
    projects = sa.Table(
        "projects",
        metadata,
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
    )
    pages = sa.Table(
        "pages",
        metadata,
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("project_id", sa.Integer(), nullable=True),
        sa.Column("current_version_no", sa.Integer(), nullable=False),
        sa.Column("file_type", sa.String(32), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
    )
    page_versions = sa.Table(
        "page_versions",
        metadata,
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("page_id", sa.Integer(), nullable=False),
        sa.Column("version_no", sa.Integer(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
    )
    resources = sa.Table(
        "page_version_component_resources",
        metadata,
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("project_id", sa.Integer(), nullable=True),
        sa.Column("page_id", sa.Integer(), nullable=False),
        sa.Column("page_version_id", sa.Integer(), nullable=False),
        sa.Column("component_name", sa.String(128), nullable=False),
        sa.Column("resource_attr", sa.String(64), nullable=False),
        sa.Column("resource_name", sa.String(255), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.UniqueConstraint(
            "page_version_id",
            "component_name",
            "resource_attr",
            "resource_name",
            name="uq_page_version_component_resources_unique_resource",
        ),
    )
    engine = sa.create_engine("sqlite:///:memory:")
    metadata.create_all(engine)
    try:
        with engine.begin() as connection:
            migration.op = Operations(MigrationContext.configure(connection))
            yield migration, connection, projects, pages, page_versions, resources
    finally:
        engine.dispose()


def test_migration_static_helper_parser_matches_runtime_parser() -> None:
    """迁移内置静态 helper 提取函数必须与 ResourceReferenceParser 输出完全一致。"""

    migration = _load_migration_module()
    sample_source = """
    <script setup>
    const a = useAssetSrc("hero_cover")
    const b = useAssetBackground('bg\\'quote')
    const c = resolveResourcePath("chart\\\\one")
    const d = useIcon("badge_ok")
    const dup = useAssetSrc("hero_cover")
    const dyn = useAssetSrc(dynamicVar)
    </script>
    <template><Icon name="template_only" /></template>
    """
    assert migration._collect_static_asset_call_names(sample_source) == ResourceReferenceParser.collect_static_asset_call_names(
        [sample_source]
    )


def test_upgrade_backfills_protected_pages_including_archived_and_is_idempotent(migration_database) -> None:
    """仅回填受保护 Vue 页当前版本（含归档页与无项目页），不破坏现有索引且二次执行 0 插入。"""

    migration, connection, projects, pages, page_versions, resources = migration_database

    deleted_at = datetime.now(UTC)
    connection.execute(
        projects.insert(),
        [
            {"id": 1, "deleted_at": None},
            {"id": 2, "deleted_at": deleted_at},
        ],
    )
    connection.execute(
        pages.insert(),
        [
            {"id": 10, "project_id": 1, "current_version_no": 2, "file_type": "vue", "status": "active", "deleted_at": None},
            {"id": 11, "project_id": 1, "current_version_no": 1, "file_type": "vue", "status": "archived", "deleted_at": None},
            {"id": 12, "project_id": None, "current_version_no": 1, "file_type": "vue", "status": "active", "deleted_at": None},
            {"id": 13, "project_id": 1, "current_version_no": 1, "file_type": "vue", "status": "active", "deleted_at": deleted_at},
            {"id": 14, "project_id": 2, "current_version_no": 1, "file_type": "vue", "status": "active", "deleted_at": None},
            {"id": 15, "project_id": 1, "current_version_no": 1, "file_type": "md", "status": "active", "deleted_at": None},
        ],
    )
    connection.execute(
        page_versions.insert(),
        [
            {"id": 100, "page_id": 10, "version_no": 1, "content": "<script setup>useAssetSrc('old_v1_asset')</script>"},
            {"id": 101, "page_id": 10, "version_no": 2, "content": "<script setup>useAssetSrc('active_src'); useIcon('active_icon')</script>"},
            {"id": 102, "page_id": 11, "version_no": 1, "content": "<script setup>useAssetBackground('archived_bg'); resolveResourcePath('archived_path')</script>"},
            {"id": 103, "page_id": 12, "version_no": 1, "content": "<script setup>useIcon('orphan_page_icon')</script>"},
            {"id": 104, "page_id": 13, "version_no": 1, "content": "<script setup>useAssetSrc('soft_deleted_page')</script>"},
            {"id": 105, "page_id": 14, "version_no": 1, "content": "<script setup>useAssetSrc('soft_deleted_project_page')</script>"},
            {"id": 106, "page_id": 15, "version_no": 1, "content": "useAssetSrc('markdown_ignored')"},
        ],
    )
    connection.execute(
        resources.insert(),
        [
            {
                "project_id": 1,
                "page_id": 10,
                "page_version_id": 101,
                "component_name": "Icon",
                "resource_attr": "name",
                "resource_name": "existing_template_icon",
            },
            {
                "project_id": 1,
                "page_id": 10,
                "page_version_id": 101,
                "component_name": "AssetHelper",
                "resource_attr": "name",
                "resource_name": "active_icon",
            },
        ],
    )

    migration.upgrade()

    rows = (
        connection.execute(
            sa.select(
                resources.c.page_id,
                resources.c.page_version_id,
                resources.c.component_name,
                resources.c.resource_name,
            ).order_by(resources.c.page_version_id.asc(), resources.c.component_name.asc(), resources.c.resource_name.asc())
        )
        .mappings()
        .all()
    )
    assert [(r["page_id"], r["page_version_id"], r["component_name"], r["resource_name"]) for r in rows] == [
        (10, 101, "AssetHelper", "active_icon"),
        (10, 101, "AssetHelper", "active_src"),
        (10, 101, "Icon", "existing_template_icon"),
        (11, 102, "AssetHelper", "archived_bg"),
        (11, 102, "AssetHelper", "archived_path"),
        (12, 103, "AssetHelper", "orphan_page_icon"),
    ]

    inserts: list[str] = []

    @sa.event.listens_for(connection, "before_cursor_execute")
    def _collect_inserts(conn, cursor, statement, parameters, context, executemany):
        if statement.lstrip().upper().startswith("INSERT"):
            inserts.append(statement)

    migration.upgrade()
    assert inserts == []

    # 降级安全幂等，不破坏已写入索引。
    migration.downgrade()
    after_downgrade = connection.execute(sa.select(sa.func.count()).select_from(resources)).scalar_one()
    assert after_downgrade == 6
