"""文件功能：组织预复制、维护窗口、数据库加密、快照校验、发布与独立恢复。"""

import asyncio
import json
import os
import tempfile
from pathlib import Path

from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import serialization

from app.core.time_utils import utc_now
from app.db.backup import capture, connect, references, restore_database
from app.schemas.backup import BackupPolicy, BackupSnapshot
from app.services.signing_identity import load_signing_keyring, resolve_ai_secret_key

from .crypto import BLOCK, BackupError, Writer, atomic_file, decrypt, sync_dir
from .durability import sync_tree
from .historical import current_binding
from .layout import check_space
from .objects import Copier
from .vault import Vault


def secrets(settings) -> dict:
    """只收集恢复所需的身份与服务配置，绝不复制仓库本身的密钥。"""
    signing = load_signing_keyring(settings).signing
    pem = signing.private_key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    )
    ai = resolve_ai_secret_key(settings)
    Fernet(ai.encode())
    credentials = {}
    for name in ("render_service_credential", "runtime_build_worker_credential"):
        path = getattr(settings, name + "_file")
        credentials[name] = Path(path).read_text().strip() if path else getattr(settings, name)
    return {
        "ai_secret": ai,
        "rsa": pem.decode(),
        "kid": signing.kid,
        "credentials": credentials,
        "timezone": settings.app_timezone,
    }


def compatible(summary: BackupSnapshot) -> None:
    """恢复工具仅接受与当前代码匹配的迁移头，禁止迁移覆盖错版数据。"""
    from alembic.script import ScriptDirectory

    migrations = Path(__file__).resolve().parents[3] / "migrations"
    heads = ScriptDirectory(str(migrations)).get_heads()
    if summary.revision != ",".join(sorted(heads)):
        raise BackupError(f"请换用与备份数据库版本 {summary.revision} 匹配的镜像执行恢复。")


def validate(vault: Vault, item: BackupSnapshot, progress, target: Path | None = None, object_target: Path | None = None) -> dict:
    """只在私有暂存区输出已验证数据。无目标目录时执行完整性预检。"""
    index = vault.index(item)
    private = index["secrets"]
    Fernet(private["ai_secret"].encode())
    serialization.load_pem_private_key(private["rsa"].encode(), password=None)
    progress.begin("校验数据库及文件", item.count + 1, item.logical_bytes)

    def extract(source: Path, label: str, digest: str, size: int, dest: str) -> None:
        """逐块认证并比对明文摘要，任一失败都不允许对外发布。"""
        progress.check()
        if target:
            path = (object_target if label == "object" and object_target else target) / dest
            path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            with path.open("xb") as file:

                def write(chunk):
                    progress.advance(chunk)
                    file.write(chunk)

                pair = decrypt(source, vault.key, label, write)
                file.flush()
                os.fsync(file.fileno())
        else:
            pair = decrypt(source, vault.key, label, progress.advance)
        if pair != (digest, size):
            raise BackupError(f"备份校验失败 {dest}。")
        progress.done()

    extract(
        vault.snapshots / f"{item.id}.db",
        item.id,
        index["database_hash"],
        item.database_bytes,
        "web_presentation.db" if item.database == "sqlite" else "postgres.dump",
    )
    for name, (digest, size) in index["objects"].items():
        extract(vault.blob(digest), "object", digest, size, name)
    return private


async def create(
    vault: Vault, settings, window, progress, automatic: bool, initial_policy: BackupPolicy | None = None
) -> BackupSnapshot:
    """先传大文件；仅在最后取快照及补齐差量期间阻止写请求，发布前全量校验。"""
    from app.core.config import get_settings

    sid = progress.job.snapshot_id
    policy = initial_policy or vault.policy()
    progress.job.mode = policy.mode
    copier = Copier(vault, settings, progress)
    with connect(settings.database_url) as conn:
        preliminary = references(conn, policy)
    await copier.copy(preliminary, preliminary=True)
    progress.begin("等待业务任务排空")
    with tempfile.TemporaryDirectory(prefix="wp-db-") as directory:
        raw = Path(directory) / "database"
        with window.pause(settings.database_url, progress.check):
            if settings is not get_settings():
                raise BackupError("系统配置在备份期间发生变化，请重试。")
            progress.begin("生成数据库快照")
            captured = utc_now()
            private = secrets(settings)
            database, rev, rows = capture(settings.database_url, policy, raw, progress.check, private["ai_secret"])
            try:
                async with asyncio.timeout(90):
                    objects = await copier.copy(rows)
            except TimeoutError as exc:
                raise BackupError("补齐文件超时，已恢复业务写入。请核对对象存储后重试。") from exc
        db_size = raw.stat().st_size
        progress.begin("加密数据库", 1, db_size)
        with atomic_file(vault.snapshots / f"{sid}.db") as file, raw.open("rb") as source:
            writer = Writer(file, vault.key, sid)
            while chunk := source.read(BLOCK):
                progress.advance(chunk)
                writer.write(chunk)
            db_hash = writer.finish()
        progress.done()

    summary = BackupSnapshot(
        id=sid,
        created_at=captured,
        automatic=automatic,
        database=database,
        revision=rev,
        version=settings.app_version,
        source=settings.asset_storage_driver,
        mode=policy.mode,
        screenshots=policy.mode == "independent" and policy.screenshots,
        builds=policy.mode == "independent" and policy.builds,
        count=len(objects),
        logical_bytes=db_size + sum(size for _, size in objects.values()),
        added_bytes=db_size + copier.added,
        database_bytes=db_size,
    )
    index = {"objects": objects, "database_hash": db_hash, "secrets": private}
    if summary.mode == "lightweight" and settings.asset_storage_driver == "local" and os.getenv("WP_FNOS_INSTANCE"):
        index["local_binding"] = current_binding()
    vault.write(f"snapshots/{sid}.index", index)
    validate(vault, summary, progress)
    if initial_policy:
        compatible(summary)
    progress.check()
    vault.write(f"snapshots/{sid}.meta", summary.model_dump(mode="json"))
    sync_dir(vault.root)
    return summary


def restore(vault: Vault, item: BackupSnapshot, destination: Path, progress, pg_url: str | None, *, object_target: Path | None = None, storage_source: str | None = None) -> os.stat_result | None:
    """认证后生成新副本，分卷时返回改名前的目录身份，供绑定时复核。"""
    compatible(item)
    destination = destination.absolute()
    if destination.exists() or destination.is_symlink() or destination.resolve().is_relative_to(vault.root):
        raise BackupError("恢复目标须为仓库以外的全新目录。")
    if item.mode == "lightweight" and object_target:
        raise BackupError("轻量恢复不写入对象卷。")
    if object_target and any(
        object_target.resolve().is_relative_to(path) or path.is_relative_to(object_target.resolve())
        for path in (vault.root, destination.resolve())
    ):
        raise BackupError("数据库、对象副本与备份仓库必须独立。")
    check_space(destination, object_target, item)
    with tempfile.TemporaryDirectory(prefix=".wp-restore-", dir=destination.parent) as directory:
        temp = Path(directory)
        data = temp / "data"
        data.mkdir(mode=0o700)
        from contextlib import ExitStack

        with ExitStack() as stack:
            objects = None
            if object_target:
                staging = stack.enter_context(tempfile.TemporaryDirectory(prefix=".wp-restore-", dir=object_target.parent))
                objects = Path(staging) / "objects"
                objects.mkdir(mode=0o700)
            private = validate(vault, item, progress, data, objects)
            credentials = {
                "runtime_rsa_key_id": private["kid"],
                "app_timezone": private["timezone"],
                **private["credentials"],
            }
            for filename, value in (
                ("ai_secret.key", private["ai_secret"]),
                ("runtime_rsa_key.pem", private["rsa"]),
                ("restore-settings.json", json.dumps(credentials, indent=2)),
            ):
                with atomic_file(data / filename) as file:
                    file.write(value.encode())
            pg = item.database == "postgresql"
            path = data / ("postgres.dump" if pg else "web_presentation.db")
            restore_database(path, item, pg_url, private["ai_secret"], storage_source=storage_source)
            if pg:
                path.unlink()
            progress.check()
            if not pg:
                with path.open("rb+") as db:
                    os.fsync(db.fileno())
            sync_tree(data)
            if destination.exists():
                raise BackupError("恢复目录已被占用。")
            object_identity = None
            if objects:
                if object_target.exists() or object_target.is_symlink():
                    raise BackupError("对象目标已被占用。")
                sync_tree(objects)
                object_identity = objects.stat()
                objects.rename(object_target)
                sync_dir(object_target.parent)
                sync_dir(object_target.parent.parent)
            # 共享目录发布后可能被用户或挂载替换。私有提交失败时保留待核对的副本。
            data.rename(destination)
            sync_dir(destination.parent)
            sync_dir(destination.parent.parent)
            return object_identity
