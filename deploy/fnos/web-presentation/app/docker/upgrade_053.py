"""文件功能：在断网的 Lite 一次性容器内只读迁移飞牛 0.5.3，校验副本后写入实例标记。"""

import hashlib
import json
import os
import re
import shutil
import sqlite3
import stat
import sys
from contextlib import closing
from pathlib import Path

from app.scripts.fnos_verify import verify
from app.services.backups.crypto import BackupError, atomic_file
from app.services.backups.engine import validate
from app.services.backups.lite import directory, state
from app.services.backups.progress import Progress
from app.services.backups.vault import Vault
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives.serialization import load_pem_private_key

# 私有数据只按白名单分流公开的对象前缀，其他文件一律留在私有卷。
OBJECTS = {"assets", "page-screenshots", "build-artifacts", "ai-agent-attachments",
           "ai-agent-tool-images", "render-results"}
VAULT = {"identity", ".lock", "setup", "policy", "scheduled", "jobs", "objects", "snapshots"}
OLD, BACKUPS = Path("/old-data"), Path("/old-vault")
NEW, STORE, REPO = Path("/candidate"), Path("/objects"), Path("/vault")


def walk(root):
    """只枚举普通文件和真实目录。拒绝跨设备、软链接、硬链接及特殊文件。"""
    device = root.stat().st_dev
    for path in root.iterdir():
        info = path.lstat()
        if info.st_dev != device or stat.S_ISLNK(info.st_mode):
            raise BackupError("目录中有非预期的挂载或链接。")
        if stat.S_ISDIR(info.st_mode):
            yield from walk(path)
        elif stat.S_ISREG(info.st_mode) and info.st_nlink == 1:
            yield path
        else:
            raise BackupError("目录包含特殊文件或硬链接。")


def plan():
    """原样保留根目录与所有历史版本的相对路径，凭证和缓存不得随素材迁出。"""
    for path in walk(OLD):
        rel = path.relative_to(OLD)
        parts = rel.parts
        if parts[0] in {".wp-instance", ".wp-takeover", ".wp-first-start", ".fnos-admin-password",
                        ".wp-legacy-053", ".wp-ever-active", ".wp-active.copy.json"}:
            raise BackupError("旧布局不完整或已经迁移。")
        offset = 2 if parts[0] == ".wp-versions" else 0
        if offset and (len(parts) < 3 or not re.fullmatch("[0-9a-f]{32}", parts[1])):
            raise BackupError("历史版本路径异常。")
        # SHM 是 SQLite 可重建的共享内存索引；校验时会重写它。WAL 本身必须完整复制。
        if parts[offset:] == ("web_presentation.db-shm",):
            continue
        target = STORE if parts[offset] in OBJECTS else NEW
        yield path, target / rel
    for path in walk(BACKUPS):
        rel = path.relative_to(BACKUPS)
        if rel.parts[0] not in VAULT:
            raise BackupError("旧备份目录存在未识别的文件，请先核对。")
        yield path, REPO / rel


def digest(path):
    """逐块核对断点续传及落盘文件，避免大文件全部读入内存。"""
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").digest()


def copy_verified(source, dest, owner):
    """只写新文件；重试可复用逐字节相同的副本，但不能覆盖不相符的文件。"""
    root = next(base for base in (NEW, STORE, REPO) if dest.is_relative_to(base))
    folder = root
    for part in dest.relative_to(root).parts[:-1]:
        folder = folder / part
        if not folder.exists():
            folder.mkdir(mode=0o700)
            os.chown(folder, *owner, follow_symlinks=False)
        if folder.is_symlink() or not folder.is_dir():
            raise BackupError("目标目录不安全。")
    if not dest.exists():
        with atomic_file(dest) as output, source.open("rb") as stream:
            shutil.copyfileobj(stream, output, 1024 * 1024)
            os.fchown(output.fileno(), *owner)
    if dest.is_symlink() or not dest.is_file() or digest(source) != digest(dest):
        raise BackupError("副本与原文件不一致。")


def check_database(root):
    """以应用账号在副本中读取 WAL 和活动数据库，缺表、错版或密钥不可用均中止。"""
    db = root / "web_presentation.db"
    with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)) as conn:
        if conn.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
            raise BackupError("旧数据库完整性检查未通过。")
        if conn.execute("SELECT version_num FROM alembic_version").fetchall() != [("20261212_0300",)]:
            raise BackupError("数据库版本与 0.5.3 不符。")
        if not conn.execute("SELECT 1 FROM users WHERE role='platform_admin' AND status='active'").fetchone():
            raise BackupError("缺少可登录的原管理员。")
    Fernet((root / "ai_secret.key").read_bytes().strip())
    load_pem_private_key((root / "runtime_rsa_key.pem").read_bytes(), password=None)


def check_copy(instance):
    """保持活动和历史指针。为分卷对象增加挂载标记，不触发恢复或重新初始化密钥。"""
    record = state(NEW)
    if "pending" in record:
        raise BackupError("请先在旧版本完成恢复切换。")
    active = directory(NEW, record["active"])
    check_database(active)
    if active != NEW:
        settings = json.loads((active / "restore-settings.json").read_bytes())
        if not settings.get("runtime_rsa_key_id") or "split" in settings:
            raise BackupError("活动版本配置不完整或已经分卷。")
    versions = NEW / ".wp-versions"
    if versions.is_dir():
        for version in versions.iterdir():
            dest = directory(STORE, version.name)
            dest.mkdir(mode=0o700, parents=True, exist_ok=True)
            with atomic_file(dest / ".wp-ready") as marker:
                marker.write(version.name.encode())
    key = NEW / "backup.key"
    if verify(REPO, key, instance) != "empty":
        vault = Vault(REPO, key)
        vault.policy()
        for snapshot in vault.history():
            validate(vault, snapshot, Progress("verify", snapshot.id, "offline"))
    with atomic_file(NEW / ".wp-instance") as marker:
        marker.write(instance.encode())


def migrate(instance, owner):
    """先清点完整路径闭包和每块盘所需空间，再复制并以无特权账号执行验证。"""
    if not re.fullmatch("[0-9a-f]{32}", instance):
        raise BackupError("实例编号无效。")
    if (OLD / ".wp-versions").exists() and not (OLD / ".wp-active.json").is_file():
        raise BackupError("发现历史目录但缺少活动指针，禁止回退到卷根数据库。")
    items = dict(plan())
    existing = set()
    for root in (NEW, STORE, REPO):
        existing.update(walk(root))
    allowed = set(items.values()) | {
        NEW / ".wp-instance", NEW / ".wp-legacy-053/web-presentation.env",
        STORE / ".wp-ready", REPO / ".wp-repository",
    }
    for db in items.values():
        if db.name == "web_presentation.db" and db.is_relative_to(NEW):
            allowed.add(db.with_name(db.name + "-shm"))
            wal = db.with_name(db.name + "-wal")
            if wal.exists() and wal.stat().st_size == 0:
                allowed.add(wal)
    if (NEW / ".wp-versions").is_dir():
        allowed.update(directory(STORE, path.name) / ".wp-ready" for path in (NEW / ".wp-versions").iterdir())
    if existing - allowed or (STORE / ".wp-ready").read_text() != instance:
        raise BackupError("迁移目录中包含未登记文件。")
    devices = {root: root.stat().st_dev for root in (NEW, STORE, REPO)}
    available = {device: shutil.disk_usage(root).free for root, device in devices.items()}
    for src, dest in items.items():
        if dest not in existing:
            device = next(dev for base, dev in devices.items() if dest.is_relative_to(base))
            available[device] -= src.stat().st_size
    if min(available.values()) < 0:
        raise BackupError("剩余空间不足。")
    for src, dest in items.items():
        copy_verified(src, dest, owner)
    os.setgroups([])
    os.setgid(owner[1])
    os.setuid(owner[0])
    check_copy(instance)


if __name__ == "__main__":
    os.umask(0o077)
    try:
        migrate(sys.argv[1], (int(sys.argv[2]), int(sys.argv[3])))
    except BackupError as exc:
        sys.exit(str(exc))
    except Exception as exc:  # noqa: BLE001 - 入口只记录错误类别，避免输出密钥、配置或文件内容。
        sys.exit(f"迁移失败（{type(exc).__name__}），请检查原目录、数据库和密钥。")
