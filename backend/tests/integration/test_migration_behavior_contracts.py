"""文件功能：P4 迁移行为契约——升级后业务不变量，替代源码文本断言。"""

from __future__ import annotations

import json
import os
import sqlite3
from pathlib import Path

import pytest
from sqlalchemy import create_engine, inspect

from tests.fixtures.migrations import run_alembic as _run_alembic
from tests.fixtures.migrations import run_alembic_cli


def _backend_root() -> Path:
    return Path(__file__).resolve().parents[2]


def _sqlite_env(database_path: Path) -> dict[str, str]:
    env = os.environ.copy()
    env["DATABASE_URL"] = f"sqlite+aiosqlite:///{database_path.as_posix()}"
    env["REDIS_URL"] = "memory://p4-migration-contract"
    return env


def test_upgrade_head_sqlite_preserves_partial_unique_contracts(tmp_path: Path) -> None:
    """升级 head 后：活跃 run 唯一、截图去重唯一、布尔列可移植写入。"""

    backend_root = _backend_root()
    database_path = tmp_path / "p4-head.db"
    run_alembic_cli(backend_root, _sqlite_env(database_path))

    with sqlite3.connect(database_path) as connection:
        tables = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )
        }
        assert {"pages", "ai_agent_runs", "ai_agent_external_batches", "page_screenshot_jobs", "system_settings"} <= tables

        connection.execute(
            "INSERT INTO system_settings (key, value, category, is_secret, updated_at) "
            "VALUES ('app_timezone', '\"Asia/Shanghai\"', 'general', 0, CURRENT_TIMESTAMP)"
        )
        row = connection.execute(
            "SELECT key, value, category FROM system_settings WHERE key='app_timezone'"
        ).fetchone()
        assert row == ("app_timezone", '"Asia/Shanghai"', "general")

        # 行为断言：同一 session+agent 只能有一个活跃 run
        connection.execute(
            "INSERT INTO users (username, password_hash, display_name, role, status, "
            "preview_size_presets, created_at, updated_at) "
            "VALUES ('p4u', 'h', 'p4', 'admin', 'active', '[]', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
        )
        connection.execute(
            "INSERT INTO workspaces (code, name, created_by, updated_by, status, created_at, updated_at) "
            "VALUES ('p4ws', 'p4', 1, 1, 'active', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
        )
        connection.execute(
            "INSERT INTO ai_agent_sessions "
            "(session_id, agent_id, user_id, workspace_id, focus_mode, work_scope_mode, "
            "allowed_project_ids_json, focus_version, metadata_json, created_at, updated_at) "
            "VALUES ('s1', 'agent-coordinator', 1, 1, 'follow_route', 'workspace', '[]', 0, '{}', "
            "CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
        )
        connection.execute(
            "INSERT INTO ai_agent_runs "
            "(run_id, session_id, agent_id, user_id, status, scope_type, workspace_id, source, "
            "input_payload_json, message_history_json, event_index, created_at, updated_at) "
            "VALUES ('r1', 's1', 'agent-coordinator', 1, 'running', 'workspace', 1, 'test', '{}', '[]', 0, "
            "CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
        )
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute(
                "INSERT INTO ai_agent_runs "
                "(run_id, session_id, agent_id, user_id, status, scope_type, workspace_id, source, "
                "input_payload_json, message_history_json, event_index, created_at, updated_at) "
                "VALUES ('r2', 's1', 'agent-coordinator', 1, 'waiting_external', 'workspace', 1, 'test', "
                "'{}', '[]', 0, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
            )
        connection.rollback()

        # 行为断言：render 唯一槽位占用
        indexes = list(connection.execute("PRAGMA index_list('render_attempts')"))
        assert any("worker_epoch_active" in (row[1] or "") for row in indexes)

        # 行为断言：聊天模型配置已瘦身移除冗余列，供应商移除 catalog_provider_key
        chat_model_cols = {row[1] for row in connection.execute("PRAGMA table_info('ai_chat_model_configs')")}
        assert {
            "model_type",
            "supports_image_input",
            "context_window_tokens",
            "history_token_ratio",
            "model_capability_json",
            "catalog_provider_key",
        }.isdisjoint(chat_model_cols)
        assert "protocol_key" in chat_model_cols
        chat_provider_cols = {row[1] for row in connection.execute("PRAGMA table_info('ai_chat_provider_configs')")}
        assert "catalog_provider_key" not in chat_provider_cols
        assert "provider_key" in chat_provider_cols
        slot_cols = {row[1] for row in connection.execute("PRAGMA table_info('ai_chat_slot_bindings')")}
        assert "model_config_id" in slot_cols and "llm_config_id" not in slot_cols


def test_remote_render_migration_behavior_clears_screenshot_pointers(tmp_path: Path) -> None:
    """20260910 离线转换必须清空当前截图指针，历史对象语义为“待生成”。"""

    backend_root = _backend_root()
    database_path = tmp_path / "p4-screenshot.db"
    env = _sqlite_env(database_path)
    _run_alembic(backend_root, env, "20260904_0100")

    with sqlite3.connect(database_path) as connection:
        connection.execute(
            "INSERT INTO users (username, password_hash, display_name, role, status, "
            "preview_size_presets, created_at, updated_at) "
            "VALUES ('p4s', 'h', 'p4', 'admin', 'active', '[]', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
        )
        connection.execute(
            "INSERT INTO workspaces (code, name, created_by, updated_by, status, created_at, updated_at) "
            "VALUES ('p4s', 'p4', 1, 1, 'active', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
        )
        # pages 表结构随版本变化；若无 screenshot_storage_key 则跳过
        cols = {row[1] for row in connection.execute("PRAGMA table_info(pages)")}
        if "screenshot_storage_key" not in cols:
            pytest.skip("目标 revision 尚无 screenshot_storage_key")
        connection.execute(
            "INSERT INTO pages (workspace_id, code, title, page_content, file_type, status, "
            "screenshot_storage_key, screenshot_version_no, created_at, updated_at) "
            "VALUES (1, 'p', 't', '<template/>', 'vue', 'active', 'old-key', 3, "
            "CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
        )
        connection.commit()

    _run_alembic(backend_root, env, "head")

    with sqlite3.connect(database_path) as connection:
        row = connection.execute(
            "SELECT screenshot_storage_key, screenshot_version_no FROM pages WHERE code='p'"
        ).fetchone()
        assert row is not None
        assert row[0] is None
        assert row[1] is None


def test_slideshow_migration_backfills_defaults_and_keeps_route_overrides_empty(tmp_path: Path) -> None:
    """完整升级链验证列默认、路由继承，以及已部署旧放映数据的强制转换。"""

    backend_root = _backend_root()
    database_path = tmp_path / "p4-slideshow.db"
    env = _sqlite_env(database_path)
    _run_alembic(backend_root, env, "20261016_0100")

    with sqlite3.connect(database_path) as connection:
        connection.execute(
            "INSERT INTO users (username, password_hash, display_name, role, status, "
            "preview_size_presets, created_at, updated_at) "
            "VALUES ('p4ss', 'h', 'p4', 'admin', 'active', '[]', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
        )
        connection.execute(
            "INSERT INTO workspaces (code, name, created_by, updated_by, status, created_at, updated_at) "
            "VALUES ('p4ss', 'p4', 1, 1, 'active', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
        )
        connection.execute(
            "INSERT INTO projects (workspace_id, code, name, status, theme_config_yaml, created_at, updated_at) "
            "VALUES (1, 'p4ss', 'p4', 'active', '{}', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
        )
        connection.execute(
            "INSERT INTO pages (code, page_content, file_type, title, status, workspace_id, project_id, "
            "created_at, updated_at) "
            "VALUES ('p4ss', '<template/>', 'vue', 'p4', 'active', 1, 1, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
        )
        connection.execute(
            "INSERT INTO project_routes (project_id, route, \"order\", hidden, page_id, route_type, "
            "created_at, updated_at) "
            "VALUES (1, 'home', 0, 0, 1, 'page', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
        )
        connection.commit()

    _run_alembic(backend_root, env, "20261030_0100")

    with sqlite3.connect(database_path) as connection:
        row = connection.execute(
            "SELECT slideshow_config_json FROM projects WHERE code='p4ss'"
        ).fetchone()
        assert row is not None
        payload = json.loads(row[0])
        assert payload == {'transition': {'effect': 'fade', 'duration_ms': 400}, 'advance': {'mode': 'manual', 'delay_ms': 5000, 'completion_delay_ms': 300}, 'loop': False}

        route_row = connection.execute(
            "SELECT transition_json, advance_json FROM project_routes WHERE project_id=1"
        ).fetchone()
        assert route_row == (None, None)

        # 新项目未显式写入放映配置时，数据库默认值必须仍是完整对象。
        connection.execute(
            "INSERT INTO projects (workspace_id, code, name, status, theme_config_yaml, created_at, updated_at) "
            "VALUES (1, 'p4ss-new', 'p4', 'active', '{}', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
        )
        default_row = connection.execute(
            "SELECT slideshow_config_json FROM projects WHERE code='p4ss-new'"
        ).fetchone()
        assert json.loads(default_row[0]) == payload

        # 模拟已经部署到仅改默认值版本的旧库；下一 revision 必须转换真实历史 JSON。
        legacy_project = {
            "transition": {"effect": "push", "duration_ms": 700},
            "advance": {"mode": "timer", "delay_ms": 9000, "media_timeout_ms": 300000},
            "loop": True, "auto_start": False,
        }
        connection.execute("UPDATE projects SET slideshow_config_json=? WHERE code='p4ss'", (json.dumps(legacy_project),))
        connection.execute(
            "UPDATE project_routes SET advance_json=? WHERE project_id=1",
            (json.dumps({"mode": "timeline_end", "delay_ms": 8000, "timeline_timeout_ms": 300000}),),
        )
        connection.commit()

    _run_alembic(backend_root, env, "head")

    from app.schemas.slideshow import (
        load_route_advance_override,
        load_slideshow_settings,
    )

    with sqlite3.connect(database_path) as connection:
        migrated = load_slideshow_settings(json.loads(connection.execute(
            "SELECT slideshow_config_json FROM projects WHERE code='p4ss'",
        ).fetchone()[0]))
        assert migrated.transition.effect == "push" and migrated.transition.duration_ms == 700
        assert migrated.advance.mode == "timer" and migrated.advance.delay_ms == 9000
        assert migrated.advance.completion_delay_ms == 300 and migrated.loop is True
        route = load_route_advance_override(json.loads(connection.execute(
            "SELECT advance_json FROM project_routes WHERE project_id=1",
        ).fetchone()[0]))
        assert route.mode == "manual" and route.delay_ms == 8000 and route.completion_delay_ms == 300


def test_migration_versions_have_no_bare_dialect_name() -> None:
    """新迁移不得裸判 dialect.name；历史迁移已收口到 helpers.dialect。"""

    versions = _backend_root() / "migrations" / "versions"
    offenders: list[str] = []
    for path in versions.glob("*.py"):
        source = path.read_text(encoding="utf-8")
        if "dialect.name" in source:
            offenders.append(path.name)
    assert offenders == []


def test_dual_database_upgrade_contract_sqlite_and_optional_postgres(tmp_path: Path) -> None:
    """提供 PostgreSQL 连接时，对拍双库升级后的表集合与部分唯一索引。"""

    pg_url = os.environ.get("P4_POSTGRES_DATABASE_URL", "").strip()
    if not pg_url:
        pytest.skip("未配置 P4_POSTGRES_DATABASE_URL，双库对拍留给 PG 专项门禁")

    backend_root = _backend_root()
    sqlite_path = tmp_path / "p4-dual.db"
    _run_alembic(backend_root, _sqlite_env(sqlite_path))

    with sqlite3.connect(sqlite_path) as connection:
        sqlite_tables = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
            )
        }
        sqlite_indexes = _index_names(connection, "ai_agent_runs")

    assert _PARTIAL_UNIQUE_INDEX in sqlite_indexes

    env = os.environ.copy()
    env["DATABASE_URL"] = pg_url
    env["REDIS_URL"] = "memory://p4-dual-pg"
    _run_alembic(backend_root, env)

    sync_engine = create_engine(_to_sync_postgresql_url(pg_url))
    try:
        inspector = inspect(sync_engine)
        postgres_tables = set(inspector.get_table_names())
        postgres_indexes = {row["name"] for row in inspector.get_indexes("ai_agent_runs")}
    finally:
        sync_engine.dispose()

    assert postgres_tables == sqlite_tables, (
        f"双库表集合不一致：仅 PostgreSQL={sorted(postgres_tables - sqlite_tables)}，"
        f"仅 SQLite={sorted(sqlite_tables - postgres_tables)}"
    )
    assert _PARTIAL_UNIQUE_INDEX in postgres_indexes


def test_page_asset_helper_index_migration_backfills_protected_pages_on_upgrade(tmp_path: Path) -> None:
    """20261206_0100 数据迁移应在真实 Alembic 升级时回填活跃页与归档页，跳过软删项目页且可降级重升。"""

    backend_root = _backend_root()
    database_path = tmp_path / "p4-helper-backfill.db"
    env = _sqlite_env(database_path)
    _run_alembic(backend_root, env, "20261205_0100")

    with sqlite3.connect(database_path) as connection:
        connection.execute(
            "INSERT INTO users (username, password_hash, display_name, role, status, "
            "preview_size_presets, created_at, updated_at) "
            "VALUES ('helper_u', 'h', 'Helper User', 'admin', 'active', '[]', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
        )
        connection.execute(
            "INSERT INTO workspaces (code, name, created_by, updated_by, status, created_at, updated_at) "
            "VALUES ('helper-ws', 'Helper WS', 1, 1, 'active', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
        )
        connection.execute(
            "INSERT INTO projects (id, workspace_id, code, name, status, theme_config_yaml, deleted_at, created_at, updated_at) "
            "VALUES "
            "(1, 1, 'PRJ_ACT', '活跃项目', 'active', '{}', NULL, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP), "
            "(2, 1, 'PRJ_DEL', '软删项目', 'active', '{}', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
        )
        connection.execute(
            "INSERT INTO pages (id, code, page_content, current_version_no, file_type, title, status, "
            "workspace_id, project_id, deleted_at, created_at, updated_at) VALUES "
            "(1, 'PG_ACT', '<template/>', 1, 'vue', '活跃页', 'active', 1, 1, NULL, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP), "
            "(2, 'PG_ARCH', '<template/>', 1, 'vue', '归档页', 'archived', 1, 1, NULL, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP), "
            "(3, 'PG_PRJ_DEL', '<template/>', 1, 'vue', '软删项目页', 'active', 1, 2, NULL, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
        )
        connection.execute(
            "INSERT INTO page_versions (id, page_id, version_no, version_label, file_type, storage_type, content, is_important, created_at, updated_at) VALUES "
            "(1, 1, 1, 'v1', 'vue', 'snapshot', '<script setup>useAssetSrc(\"act_helper_img\")</script>', 0, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP), "
            "(2, 2, 1, 'v1', 'vue', 'snapshot', '<script setup>useAssetBackground(\"arch_helper_bg\")</script>', 0, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP), "
            "(3, 3, 1, 'v1', 'vue', 'snapshot', '<script setup>useIcon(\"del_proj_icon\")</script>', 0, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
        )
        connection.commit()

    _run_alembic(backend_root, env, "head")

    def _read_helper_rows(conn: sqlite3.Connection) -> list[tuple[int, str, str]]:
        return list(
            conn.execute(
                "SELECT page_id, component_name, resource_name "
                "FROM page_version_component_resources "
                "ORDER BY page_id ASC, resource_name ASC"
            ).fetchall()
        )

    with sqlite3.connect(database_path) as connection:
        assert _read_helper_rows(connection) == [
            (1, "AssetHelper", "act_helper_img"),
            (2, "AssetHelper", "arch_helper_bg"),
        ]

    # 验证 downgrade 至 20261205_0100 再升回 head 幂等无冲突。
    _run_alembic(backend_root, env, "20261205_0100", command="downgrade")
    _run_alembic(backend_root, env, "head")

    with sqlite3.connect(database_path) as connection:
        assert _read_helper_rows(connection) == [
            (1, "AssetHelper", "act_helper_img"),
            (2, "AssetHelper", "arch_helper_bg"),
        ]


_PARTIAL_UNIQUE_INDEX = "uq_ai_agent_runs_active_session_agent"


def _index_names(connection: sqlite3.Connection, table_name: str) -> set[str]:
    """读取 SQLite 表上的索引名集合。"""

    return {row[1] for row in connection.execute(f"PRAGMA index_list('{table_name}')")}


def _to_sync_postgresql_url(database_url: str) -> str:
    """把异步驱动 URL 转成同步 psycopg URL，供 inspector 对拍使用。"""

    return database_url.replace("postgresql+asyncpg://", "postgresql+psycopg://", 1)
