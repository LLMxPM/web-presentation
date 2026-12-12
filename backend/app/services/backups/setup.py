"""文件功能：检查备份目录并管理首次启用期间的恢复密钥，禁止任意路径和外部密钥导出。"""

import base64
import shutil
from pathlib import Path
from uuid import uuid4

from app.core.config import AppSettings

from .crypto import BackupError, atomic_file, generate_key
from .vault import Vault, backup_paths, require_empty


def probe(root: Path) -> int:
    """在持锁目录内实际刷盘、改名和回读，始终清理本次探针。"""
    free = shutil.disk_usage(root).free
    test = root / f".writing-check-{uuid4().hex}"
    try:
        with atomic_file(test) as file:
            file.write(b"wp-backup")
        if test.read_bytes() != b"wp-backup":
            raise BackupError("备份目录读写检测失败。")
    finally:
        test.unlink(missing_ok=True)
    return free


def prepare(settings: AppSettings, initialize: bool) -> int:
    """探测与初始化共用排他锁。重复请求只复用尚未启用的托管仓库。"""
    root, key = backup_paths(settings)
    if not (root / "identity").exists():
        require_empty(root)
    with Vault.lock(root):
        if (root / "identity").exists() or settings.backup_key_file:
            vault = Vault.configured(settings, allow_setup=True)
            if initialize and (settings.backup_key_file or not vault.setup_id):
                raise BackupError("仓库已配置，请刷新页面。")
            return probe(root)
        require_empty(root)
        if key.exists():
            raise BackupError("已存在密钥，请核对原仓库挂载，禁止覆盖。")
        free = probe(root)
        if initialize:
            if not key.parent.is_dir():
                raise BackupError("业务数据卷未就绪，无法保存恢复密钥。")
            generate_key(key)
            marker_written = False
            try:
                vault = Vault(root, key)
                vault.write("setup", uuid4().hex)
                marker_written = True
                vault.write("identity", "wp-backup-v1")
            except Exception:
                # 未发布身份前只回收本次新建文件，绝不清空目标目录。
                if not (root / "identity").exists():
                    if marker_written:
                        (root / "setup").unlink(missing_ok=True)
                    key.unlink(missing_ok=True)
                raise
        return free


def export_pending_key(settings: AppSettings) -> bytes:
    """只允许下载本平台刚生成的密钥，外部 secret 与已投用仓库均不可导出。"""
    vault = Vault.configured(settings, allow_setup=True)
    with vault.exclusive():
        if settings.backup_key_file or not vault.setup_id or vault.history():
            raise BackupError("仅首次设置时可下载平台生成的恢复密钥。")
        return base64.urlsafe_b64encode(vault.key)
