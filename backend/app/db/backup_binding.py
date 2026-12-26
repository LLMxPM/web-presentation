"""文件功能：轻量恢复时将目标部署的存储设置传入隔离库，禁止使用历史连接凭据。"""

import json
import sqlite3
from contextlib import closing
from pathlib import Path

from psycopg.types.json import Jsonb

from app.core.system_settings_spec import SYSTEM_SETTING_SPECS
from app.core.time_utils import utc_now

REBIND = "_restore_storage_rebind"


def authorize_rebind(conn, *, postgres: bool):
    """仅在轻量恢复副本中开放一次管理员重新关联存储的机会。"""
    conn.execute("DELETE FROM system_settings WHERE key = '_restore_storage_rebind'")
    stamp = utc_now()
    conn.execute(
        "INSERT INTO system_settings (key, value, category, is_secret, updated_at) "
        "VALUES ('_restore_storage_rebind', 'true', 'system', FALSE, "
        + ("%s" if postgres else "?")
        + ")",
        (stamp if postgres else stamp.isoformat(),),
    )


def transfer(source_url: str, target, *, postgres: bool):
    """只复制当前实例数据库存储项，不继承旧操作人外键、环境变量或历史凭证。"""
    from .backup import connect

    with connect(source_url) as source:
        rows = source.execute(
            "SELECT key, value FROM system_settings WHERE category='storage'"
        ).fetchall()
        target.execute("DELETE FROM system_settings WHERE category='storage'")
        for key, value in rows:
            spec = SYSTEM_SETTING_SPECS.get(key)
            if not spec or spec.category != "storage":
                continue
            if isinstance(source, sqlite3.Connection):
                value = json.loads(value)
            stamp = utc_now()
            target.execute(
                "INSERT INTO system_settings (key,value,category,is_secret,updated_at,description) VALUES ("
                + ("%s,%s,%s,%s,%s,%s" if postgres else "?,?,?,?,?,?")
                + ")",
                (
                    key,
                    Jsonb(value) if postgres else json.dumps(value),
                    "storage",
                    spec.is_secret,
                    stamp if postgres else stamp.isoformat(),
                    spec.description,
                ),
            )


def inherit_storage(source_url: str, database: Path):
    """只向已经完成预检的 SQLite 新副本写入，绝不创建缺失的数据库。"""
    with (
        closing(
            sqlite3.connect(database.resolve().as_uri() + "?mode=rw", uri=True)
        ) as conn,
        conn,
    ):
        conn.execute("PRAGMA trusted_schema = OFF")
        transfer(source_url, conn, postgres=False)
