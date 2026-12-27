"""文件功能：从同一 SQLite/PG 快照导出数据库、版本和引用清单，恢复只允许新库。"""

import os
import re
import sqlite3
import subprocess
from collections.abc import Callable
from contextlib import closing, contextmanager
from pathlib import Path

import psycopg
from cryptography.fernet import Fernet, InvalidToken
from psycopg import sql
from render_contracts.constants import REQUEST_TERMINAL_STATUSES
from sqlalchemy.engine import make_url

from app.db.profile import is_postgresql_database_url
from app.schemas.backup import BackupPolicy, MissingRecord


class SnapshotError(Exception):
    """可公开的备份数据库错误，禁止透传连接串和命令输出。"""


@contextmanager
def connect(url: str):
    """在专用备份线程打开短连接，SQLite 禁止因路径错误而创建空库。"""
    target = make_url(url)
    if is_postgresql_database_url(url):
        dsn = target.set(drivername="postgresql").render_as_string(hide_password=False)
        with psycopg.connect(dsn, connect_timeout=10) as conn:
            conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
            yield conn
    elif target.drivername.startswith("sqlite") and target.database:
        uri = Path(target.database).resolve().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True, timeout=10)) as conn:
            yield conn
    else:
        raise SnapshotError("仅支持文件型 SQLite 或 PostgreSQL。")


def busy(url: str) -> bool:
    """维护期间等在途业务完成，暂停待确认的普通会话无需排空。"""
    tables = (
        "ai_agent_runs",
        "ai_page_mutation_jobs",
        "ai_image_generation_jobs",
        "ai_agent_external_tasks",
        "project_build_jobs",
        "page_screenshot_jobs",
        "asset_render_hint_backfill_jobs",
        "api_mutation_jobs",
    )
    with connect(url) as conn:
        for table in tables:
            if conn.execute(
                f"SELECT 1 FROM {table} WHERE status IN "
                "('pending','running','waiting_provider','waiting_external','cancelling') LIMIT 1"
            ).fetchone():
                return True
        terminal = ",".join(f"'{item}'" for item in REQUEST_TERMINAL_STATUSES)
        return bool(
            conn.execute(f"SELECT 1 FROM render_requests WHERE status NOT IN ({terminal}) LIMIT 1").fetchone()
        )


def missing_candidates(url: str, name: str, digest: str) -> list[MissingRecord]:
    """只查询指定文件曾绑定的历史引用，不把待发送或运行中图片公开为候选。"""
    with connect(url) as conn:
        token = "%s" if is_postgresql_database_url(url) else "?"
        items = []
        parts = name.split("/")
        if len(parts) == 3 and parts[0] == "assets" and parts[1].isdigit():
            rows = conn.execute(
                f"SELECT id,workspace_id FROM workspace_assets WHERE file_hash={token} AND file_name={token} "
                f"AND workspace_id={token} AND status='archived' AND source_asset_id IS NOT NULL "
                "AND history_kind='write_snapshot' LIMIT 32",
                (digest, parts[2], int(parts[1])),
            )
            items = [MissingRecord(kind="history", record_id=i, workspace_id=w, digest=digest) for i, w in rows]
        attachments = conn.execute(
            f"SELECT id,workspace_id FROM ai_agent_image_attachments WHERE sha256={token} AND storage_key={token} "
            "AND ((status='archived' AND run_id IS NULL) OR (status IN ('active','archived') AND run_id IN "
            "(SELECT run_id FROM ai_agent_runs WHERE status IN ('completed','cancelled','failed')))) LIMIT 32",
            (digest, name),
        ).fetchall()
        return items + [
            MissingRecord(kind="attachment", record_id=i, workspace_id=w, digest=digest)
            for i, w in attachments
        ]


def references(conn, policy: BackupPolicy) -> list[tuple]:
    """按持久引用列举所有历史版本，已发布 staged 截图也必须保留。"""
    # 轻量点只保留快照数据库里的原始引用，禁止遍历、复制任何外部文件。
    if policy.mode == "lightweight":
        return []
    rows = [
        (f"assets/{workspace}/{name}", digest, size)
        for workspace, name, digest, size in conn.execute(
            "SELECT workspace_id, file_name, file_hash, file_size FROM workspace_assets "
            "WHERE source_asset_id IS NULL OR COALESCE(history_kind, '') <> 'missing_confirmed'"
        )
    ]
    rows.extend(conn.execute("SELECT storage_key, sha256, file_size FROM ai_agent_image_attachments WHERE status <> 'missing_confirmed'"))
    if policy.screenshots:
        rows.extend(
            conn.execute(
                "SELECT storage_key, sha256, NULL FROM page_screenshot_artifacts WHERE page_id IS NOT NULL"
            )
        )
        rows.extend(
            conn.execute(
                "SELECT screenshot_storage_key, NULL, NULL FROM pages WHERE screenshot_storage_key IS NOT NULL"
            )
        )
        rows.extend(
            conn.execute(
                "SELECT result_storage_key, result_sha256, NULL FROM page_screenshot_jobs WHERE result_storage_key IS NOT NULL"
            )
        )
    if policy.builds:
        rows.extend(
            conn.execute(
                "SELECT artifact_storage_key, artifact_sha256, artifact_size_bytes "
                "FROM project_build_jobs WHERE artifact_storage_key IS NOT NULL"
            )
        )
    return rows


def _pg_executable(command: str, version: int) -> str:
    """检测、备份与恢复共用客户端选择，避免新版恢复工具发送旧服务不支持的 transaction_timeout。"""
    legacy = Path("/usr/local/lib/wp-pg16") / command
    return str(legacy) if version < 170000 and legacy.is_file() else command


def check_dump_client(url: str) -> str:
    """主动复检时只读获取服务版本并试运行导出工具，不创建快照或向子进程传入连接串。"""
    if not is_postgresql_database_url(url):
        return ""
    try:
        with connect(url) as conn:
            version = conn.info.server_version
    except psycopg.Error as exc:
        raise SnapshotError("无法读取 PostgreSQL 服务端版本，请检查数据库连接。") from exc
    try:
        output = subprocess.check_output(
            [_pg_executable("pg_dump", version), "--version"], stderr=subprocess.DEVNULL, timeout=5
        )
    except FileNotFoundError as exc:
        raise SnapshotError("找不到 pg_dump，请安装兼容的 PostgreSQL 客户端。") from exc
    except (OSError, subprocess.SubprocessError) as exc:
        raise SnapshotError("无法运行 pg_dump，请检查客户端依赖和执行权限。") from exc
    match = re.match(rb"pg_dump \(PostgreSQL\) (\d{1,3}(?:\.\d{1,3})*)\b", output)
    if not match:
        raise SnapshotError("无法识别 pg_dump 版本，请检查 PostgreSQL 客户端。")
    client = match[1].decode("ascii")
    major = version // 10000
    if int(client.split(".")[0]) < major:
        raise SnapshotError(f"pg_dump {client} 版本过低，请安装 PostgreSQL {major} 或更高版本的客户端。")
    return f"pg_dump {client} 可用，PostgreSQL 服务端主版本为 {major}。"


def _pg(command: str, url: str, *args: str, version: int, check: Callable[[], None]) -> None:
    """传给子进程的参数不含口令，取消时先终止并等候退出再释放快照。"""
    target = make_url(url)
    env = {k: v for k, v in os.environ.items() if not k.startswith("PG")}
    if target.password:
        env["PGPASSWORD"] = target.password
    dsn = target._replace(drivername="postgresql", password=None).render_as_string()
    executable = _pg_executable(command, version)
    try:
        with subprocess.Popen(
            [executable, "--no-password", "--dbname", dsn, *args],
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        ) as proc:
            try:
                while proc.poll() is None:
                    check()
                    try:
                        proc.wait(timeout=0.5)
                    except subprocess.TimeoutExpired:
                        continue
            finally:
                if proc.poll() is None:
                    proc.kill()
            if proc.returncode:
                raise SnapshotError(f"{command} 失败，请检查客户端版本、权限、连接和磁盘空间。")
    except FileNotFoundError as exc:
        raise SnapshotError(f"找不到 {command}，请安装兼容的 PostgreSQL 客户端。") from exc


def capture(
    url: str, policy: BackupPolicy, path: Path, check: Callable[[], None], ai_secret: str
) -> tuple[str, str, list]:
    """PG 共享导出的事务快照，SQLite 从完成的独立副本查询清单。"""
    with connect(url) as conn:
        if is_postgresql_database_url(url):
            token = conn.execute("SELECT pg_export_snapshot()").fetchone()[0]
            _verify_credentials(conn, ai_secret)
            _pg(
                "pg_dump",
                url,
                "-Fc",
                "--snapshot",
                token,
                "-f",
                str(path),
                version=conn.info.server_version,
                check=check,
            )
            return "postgresql", revision(conn), references(conn, policy)
        with closing(sqlite3.connect(path)) as copy:
            conn.backup(copy, pages=256, progress=lambda *_: check())
            _verify_credentials(copy, ai_secret)
            return "sqlite", revision(copy), references(copy, policy)


def revision(conn) -> str:
    """版本号是恢复校验的一部分，不允许以 unknown 代替。"""
    versions = sorted(row[0] for row in conn.execute("SELECT version_num FROM alembic_version"))
    if not versions:
        raise SnapshotError("数据库缺少 Alembic 版本。")
    return ",".join(versions)


def _verify_credentials(conn, ai_secret: str) -> None:
    """验证快照中的模型凭证和本次密钥匹配，密文明文均不进入日志。"""
    cipher = Fernet(ai_secret.encode())
    for table in ("ai_chat_provider_configs", "ai_image_provider_configs"):
        for (value,) in conn.execute(
            f"SELECT api_key_ciphertext FROM {table} WHERE api_key_ciphertext IS NOT NULL"
        ):
            try:
                if value:
                    cipher.decrypt(value.encode())
            except InvalidToken as exc:
                raise SnapshotError("AI 凭证解密失败，请核对来源密钥。") from exc


def _normalize(conn, summary, ai_secret: str) -> None:
    """新环境默认只读回填的本地文件，避免误连原 S3；清空临时入口与排除项。"""
    if revision(conn) != summary.revision:
        raise SnapshotError("数据库版本与备份清单不一致。")
    _verify_credentials(conn, ai_secret)
    conn.execute("DELETE FROM user_sessions")
    conn.execute("DELETE FROM system_settings WHERE category = 'storage'")
    conn.execute("UPDATE ai_agent_image_attachments SET model_url=NULL, model_url_expires_at=NULL")
    conn.execute("DELETE FROM page_screenshot_artifacts WHERE page_id IS NULL")
    conn.execute("DELETE FROM system_settings WHERE key = '_restore_storage_rebind'")
    if summary.mode == "lightweight":
        from .backup_binding import authorize_rebind
        authorize_rebind(conn, postgres=summary.database == "postgresql")
        # 截图和构建记录仍可指向已接入的对象，恢复时不触碰外部存储。
        return
    if not summary.screenshots:
        conn.execute("DELETE FROM page_screenshot_artifacts")
        conn.execute(
            "UPDATE pages SET screenshot_storage_key=NULL, screenshot_version_no=NULL, "
            "screenshot_config_hash=NULL, screenshot_viewport_width=NULL, "
            "screenshot_viewport_height=NULL, screenshot_updated_at=NULL"
        )
        conn.execute("UPDATE page_screenshot_jobs SET result_storage_key=NULL, result_sha256=NULL")
    if not summary.builds:
        conn.execute(
            "UPDATE project_build_jobs SET artifact_storage_key=NULL, artifact_download_url=NULL, "
            "artifact_entry_file=NULL, artifact_sha256=NULL, artifact_size_bytes=NULL"
        )


def restore_database(path: Path, summary, pg_url: str | None, ai_secret: str, *, storage_source: str | None = None) -> None:
    """SQLite 指向已验证的新副本；PG 通过 CREATE DATABASE 保证绝不覆盖既有库。"""
    from .backup_binding import transfer

    if storage_source and summary.mode != "lightweight":
        raise SnapshotError("独立恢复不可继承外部存储。")
    if summary.database == "sqlite":
        with closing(sqlite3.connect(path)) as conn, conn:
            conn.execute("PRAGMA trusted_schema = OFF")
            if conn.execute("SELECT 1 FROM sqlite_schema WHERE type = 'trigger' LIMIT 1").fetchone():
                raise SnapshotError("不接受含自定义触发器的数据库。")
            if conn.execute("PRAGMA integrity_check").fetchone() != ("ok",):
                raise SnapshotError("SQLite 完整性校验失败。")
            _normalize(conn, summary, ai_secret)
            if storage_source:
                transfer(storage_source, conn, postgres=False)
        return
    if not pg_url or not is_postgresql_database_url(pg_url):
        raise SnapshotError("请用 WP_RESTORE_DATABASE_URL 指定新建 PostgreSQL 库的地址。")
    target = make_url(pg_url).set(drivername="postgresql")
    if not re.fullmatch("[a-zA-Z_][a-zA-Z0-9_]{0,62}", target.database or ""):
        raise SnapshotError("请提供明确的新数据库名称。")
    admin = target.set(database="postgres").render_as_string(hide_password=False)
    with psycopg.connect(admin, autocommit=True) as conn:
        version = conn.info.server_version
        conn.execute(sql.SQL("CREATE DATABASE {} TEMPLATE template0").format(sql.Identifier(target.database)))
    _pg(
        "pg_restore",
        pg_url,
        "--single-transaction",
        "--exit-on-error",
        "--no-owner",
        "--no-acl",
        str(path),
        version=version,
        check=lambda: None,
    )
    with psycopg.connect(target.render_as_string(hide_password=False)) as conn:
        _normalize(conn, summary, ai_secret)
        if storage_source:
            transfer(storage_source, conn, postgres=True)
