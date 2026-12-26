"""文件功能：在隔离目录预检、恢复单个 SQLite 副本并复核数据库与对象索引。"""

import base64
import hashlib
import json
import os
import re
import shutil
from contextlib import contextmanager
from pathlib import Path

from app.db.backup import connect, references
from app.schemas.backup import BackupPolicy

from . import lite
from .archive import members, unpack_archive
from .crypto import BackupError
from .engine import compatible, restore, validate
from .historical import current_binding, registered
from .layout import bind_candidate, candidate, check_space, describe_storage
from .objects import inventory
from .vault import Vault


def clean_abandoned(root: Path):
    """仅清理本应用标记的中断会话，保留全部已交接版本与切换前数据。"""
    staging = root / ".wp-staging"
    if not staging.is_dir() or staging.is_symlink():
        return
    current = lite.state(root) if lite.volume() else {}
    for work in staging.iterdir():
        if (
            not re.fullmatch("[a-f0-9]{32}", work.name)
            or work.is_symlink()
            or not (work / ".restore-session").is_file()
        ):
            continue
        target = lite.directory(root, work.name)
        if target.is_dir() and work.name not in (
            current.get("active"),
            current.get("pending"),
            current.get("previous"),
        ):
            if work.name == os.getenv("WP_LITE_OBJECT_VERSION"):
                continue
            if not discard_objects(target):
                continue
            shutil.rmtree(target)
        shutil.rmtree(work)


def discard_objects(target: Path) -> bool:
    """仅处理私有暂存记录绑定的独立对象副本。未知或离线卷留待挂载恢复后重试。"""
    try:
        record = json.loads((target / "restore-settings.json").read_bytes())
        if not record.get("split") or record.get("mode") == "lightweight":
            return True
        if record.get("object_version") != target.name:
            return False
        objects = candidate(target.name)
        if not objects:
            return False
        if objects.exists():
            from .layout import check_marker

            stat = objects.stat()
            if [stat.st_dev, stat.st_ino] != record.get("object_identity"):
                return False
            check_marker(objects, target.name)
            shutil.rmtree(objects)
        return True
    except (OSError, ValueError, BackupError):
        return False


class RestorePlan:
    """预检和执行分别持锁，绑定所选清单和加密索引，禁止中途换包。"""

    def __init__(self, settings, source, session_id):
        self.settings = settings
        self.sid = source.snapshot_id
        self.root = lite.volume() or settings.page_screenshot_local_root_path
        self.work = self.root / ".wp-staging" / session_id
        self.target = lite.directory(self.root, session_id)
        self.package = self.work / "upload.zip"
        self.key = None
        self.fingerprint = None
        self.created = False
        self.objects = None
        self.historical = None
        self.use_historical = False

    def prepare(self, size):
        """预留上传和解包空间，文件只落入新建会话目录。"""
        if self.work.parent.is_symlink() or self.target.exists():
            raise BackupError("暂存路径不安全。")
        self.work.mkdir(mode=0o700, parents=True)
        (self.work / ".restore-session").touch(exist_ok=False)
        if shutil.disk_usage(self.work).free < 2 * size:
            raise BackupError("暂存空间不足，上传和解包需要约两倍备份包空间。")

    def discard(self, candidate=True):
        """只清理当前会话的暂存区和未交给启动器的副本。"""
        self.key = None
        if candidate and self.created and self.target.exists():
            if lite.volume() and self.target.name in lite.state(self.root).values():
                return
            if self.objects and not discard_objects(self.target):
                return
            shutil.rmtree(self.target)
            self.created = False
        if self.work.exists():
            shutil.rmtree(self.work)

    @contextmanager
    def opened(self):
        """从已选仓库读取或使用暂存区和内存中的密钥。"""
        if self.sid:
            vault = Vault.configured(self.settings)
        else:
            vault = Vault(self.work / "vault", self.key)
        with vault.exclusive():
            if self.sid:
                item = vault.summary(self.sid)
            else:
                history = vault.history()
                if len(history) != 1:
                    raise BackupError("请选择单个恢复点的备份包。")
                item = history[0]
            signature = hashlib.sha256()
            for ext in ("meta", "index"):
                signature.update((vault.snapshots / f"{item.id}.{ext}").read_bytes())
            if self.fingerprint and signature.digest() != self.fingerprint:
                raise BackupError("恢复点已变化，请重新预检。")
            self.fingerprint = signature.digest()
            yield vault, item

    def check(self, secret, status, progress):
        """完整校验所有内容，只有预检通过才展示可执行的恢复目标。"""
        if not self.sid:
            if not secret or len(secret) > 128:
                raise BackupError("请选择原 backup.key。")
            try:
                self.key = base64.b64decode(secret.strip(), altchars=b"-_", validate=True)
            except ValueError as exc:
                raise BackupError("恢复密钥格式不正确。") from exc
            if len(self.key) != 32:
                raise BackupError("恢复密钥格式不正确。")
            names = unpack_archive(self.package, self.work / "vault", progress)
            self.package.unlink()
        with self.opened() as (vault, item):
            if not self.sid and members(vault, item) != names:
                raise BackupError("备份包包含未引用的文件或缺少对象。")
            compatible(item)
            if item.database != "sqlite":
                raise BackupError("PostgreSQL 请使用隔离新库离线恢复。")
            sizes = [size for _, size in vault.index(item)["objects"].values()]
            if item.database_bytes <= 0 or sum(sizes) + item.database_bytes != item.logical_bytes:
                raise BackupError("恢复点容量与索引不一致。")
            if self.target.exists():
                raise BackupError("目标目录已被使用。")
            self.objects = candidate(self.target.name) if item.mode == "independent" else None
            if lite.volume() and not (self.root / ".wp-active.json").exists():
                lite.publish(self.root, lite.state(self.root))
            status.required_bytes, status.free_bytes = check_space(self.target, self.objects, item)
            status.can_activate = lite.supported(self.settings, lightweight=item.mode == "lightweight")
            validate(vault, item, progress)
            if item.mode == "lightweight":
                status.storage_target = describe_storage(self.settings)
                if self.sid and status.can_activate and os.getenv("WP_FNOS_INSTANCE"):
                    binding = vault.index(item).get("local_binding")
                    if registered(binding, os.getenv("WP_FNOS_REPOSITORY")) and binding != current_binding():
                        self.historical = binding
                        version = binding["version"] or "根目录"
                        status.historical_target = f"原实例 {binding['instance'][:8]}… / {version[:8]}"
            status.snapshot = item

    def execute(self, progress):
        """原子生成新目录并核对账号及资源引用，任何异常都不触碰在线库。"""
        with self.opened() as (vault, item):
            if item.mode == "independent" and self.objects != candidate(self.target.name):
                raise BackupError("预检后对象卷配置已变化。")
            staged = restore(vault, item, self.target, progress, None, object_target=self.objects)
            self.created = True
            objects = vault.index(item)["objects"]
            bind_candidate(
                self.target, item, self.objects, objects,
                historical=self.historical if self.use_historical else None, staged=staged,
            )
            progress.begin("核对管理员与资源引用")
            with connect(f"sqlite:///{self.target}/web_presentation.db") as conn:
                if not conn.execute(
                    "SELECT 1 FROM users WHERE role='platform_admin' AND status='active' LIMIT 1"
                ).fetchone():
                    raise BackupError("副本中缺少可登录的平台管理员。")
                policy = BackupPolicy(mode=item.mode, screenshots=item.screenshots, builds=item.builds)
                for name, (digest, size) in inventory(references(conn, policy)).items():
                    actual = objects.get(name)
                    if not actual or (digest and actual[0] != digest) or (size and actual[1] != size):
                        raise BackupError("数据库资源引用与备份索引不一致。")
            progress.check()
        self.key = None
        if not self.sid:
            shutil.rmtree(self.work / "vault")
