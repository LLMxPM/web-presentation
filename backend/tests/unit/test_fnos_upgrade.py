"""文件功能：用隔离目录验证飞牛旧版分卷、活动指针、WAL、密钥和错误保护。"""

import json
import os
import runpy
import sqlite3
from contextlib import closing
from pathlib import Path
from unittest.mock import Mock

import pytest
from app.services.backups.crypto import BackupError
from app.services.backups.vault import Vault
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

pytestmark = pytest.mark.unit
INSTANCE = "e" * 32
SCRIPT = Path(__file__).resolve().parents[3] / "deploy/fnos/web-presentation/app/docker/upgrade_053.py"


@pytest.fixture
def migration(tmp_path):
    """加载随包程序，只替代 Linux 容器内的属主变更，绝不改变 pytest 进程身份。"""
    run = runpy.run_path(str(SCRIPT))["migrate"]
    env = run.__globals__
    for name in ("OLD", "NEW", "STORE", "BACKUPS", "REPO"):
        env[name] = tmp_path / name
        env[name].mkdir()
    env["os"] = Mock()
    (env["STORE"] / ".wp-ready").write_text(INSTANCE)
    (env["REPO"] / ".wp-repository").write_text(INSTANCE)
    return run


def create_old(root):
    """构造带旧迁移头和管理员的 SQLite 以及 Lite 托管凭据。"""
    root.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(root / "web_presentation.db")) as db:
        db.executescript("""
            CREATE TABLE alembic_version(version_num TEXT);
            INSERT INTO alembic_version VALUES ('20261212_0300');
            CREATE TABLE users(role TEXT, status TEXT);
            INSERT INTO users VALUES ('platform_admin', 'active');
        """)
    (root / "ai_secret.key").write_bytes(Fernet.generate_key())
    (root / "runtime_rsa_key.pem").write_bytes(rsa.generate_private_key(65537, 2048).private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    ))
    (root / "assets").mkdir()
    (root / "assets/file").write_bytes(b"asset")


def test_active_history_and_policy(migration, tmp_path):
    """升级不扁平化版本，原私有文件、备份策略和未引用素材均保留。"""
    old, new, store = tmp_path / "OLD", tmp_path / "NEW", tmp_path / "STORE"
    version = "b" * 32
    sub = Path(".wp-versions") / version
    create_old(old)
    create_old(old / sub)
    (old / sub / "restore-settings.json").write_text('{"runtime_rsa_key_id": "test"}')
    (old / sub / "assets/file").write_bytes(b"active")
    (old / ".wp-active.json").write_text(json.dumps({"active": version, "previous": ""}))
    (old / "backup.key").write_bytes(Fernet.generate_key())
    vault = Vault(tmp_path / "BACKUPS", old / "backup.key")
    with vault.exclusive(initialize=True):
        vault.write("policy", {"enabled": True, "time": "04:23"})
    for _ in range(2):
        migration(INSTANCE, (1000, 1000))
    assert (new / ".wp-active.json").read_bytes() == (old / ".wp-active.json").read_bytes()
    assert (store / sub / ".wp-ready").read_text() == version
    assert (store / sub / "assets/file").read_bytes() == b"active"
    assert (store / "assets/file").read_bytes() == b"asset"
    assert not list(store.rglob("*.key")) and not list(store.rglob("*.db"))
    assert (new / sub / "ai_secret.key").read_bytes() == (old / sub / "ai_secret.key").read_bytes()
    assert Vault(tmp_path / "REPO", new / "backup.key").policy() == vault.policy()


def test_wal(migration, tmp_path):
    """保留未合并至主文件的已提交事务，目标 SHM 索引由 SQLite 自行重建。"""
    old, new = tmp_path / "OLD", tmp_path / "NEW"
    create_old(old)
    with closing(sqlite3.connect(old / "web_presentation.db")) as src:
        src.execute("PRAGMA journal_mode=WAL")
        src.execute("CREATE TABLE projects(title TEXT)")
        src.execute("INSERT INTO projects VALUES ('from-wal')")
        src.commit()
        assert (old / "web_presentation.db-wal").stat().st_size
        migration(INSTANCE, (1000, 1000))
        with closing(sqlite3.connect(new / "web_presentation.db")) as dst:
            assert dst.execute("SELECT * FROM projects").fetchall() == [("from-wal",)]


@pytest.mark.parametrize("fault", ["link", "pending", "key", "pointer", "tamper", "wrong-version"])
def test_abort(migration, tmp_path, fault):
    """异常时不写成功标记，不改源库，也不能覆盖异常目标。"""
    old = tmp_path / "OLD"
    create_old(old)
    if fault == "link":
        os.link(old / "ai_secret.key", old / "assets/leak")
    elif fault == "pending":
        (old / ".wp-active.json").write_text(json.dumps({"active": "", "pending": "a" * 32}))
    elif fault == "key":
        (old / "backup.key").write_bytes(Fernet.generate_key())
    elif fault == "pointer":
        (old / ".wp-versions" / ("c" * 32)).mkdir(parents=True)
        (old / ".wp-versions" / ("c" * 32) / "restore-settings.json").write_text("{}")
    elif fault == "tamper":
        (tmp_path / "STORE/assets").mkdir()
        (tmp_path / "STORE/assets/file").write_bytes(b"unrelated")
    else:
        with closing(sqlite3.connect(old / "web_presentation.db")) as db:
            db.execute("UPDATE alembic_version SET version_num='unsupported'")
            db.commit()
    before = (old / "web_presentation.db").read_bytes()
    with pytest.raises(BackupError):
        migration(INSTANCE, (1000, 1000))
    assert not (tmp_path / "NEW/.wp-instance").exists()
    assert (old / "web_presentation.db").read_bytes() == before
    if fault == "tamper":
        assert (tmp_path / "STORE/assets/file").read_bytes() == b"unrelated"
