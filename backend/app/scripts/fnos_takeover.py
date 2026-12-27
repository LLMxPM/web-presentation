"""文件功能：在飞牛重装授权后核验原仓库身份，在调度器启动前关闭旧计划。"""

import logging
import os
from pathlib import Path

from app.services.backups.crypto import BackupError, sync_dir
from app.services.backups.vault import Vault


def takeover(data: Path, repository: Path):
    """只在身份与密钥匹配时关闭计划，失败保留标记供修复后重试。"""
    marker = data / ".wp-takeover"
    key = data / "backup.key"
    if not marker.is_file() or marker.is_symlink() or key.is_symlink() or repository.is_symlink():
        raise BackupError("没有有效的重装接管授权。")
    vault = Vault(repository, key)
    with vault.exclusive():
        if expected := os.getenv("WP_FNOS_REPOSITORY"):
            from .fnos_verify import verify

            verify(repository, key, expected)
        # 还没完成首次设置的空仓库继续保持 key_pending，禁止启动旧计划。
        if vault.setup_id and vault.history():
            raise BackupError("原仓库初始化状态异常。")
        policy = vault.policy()
        if policy.enabled:
            vault.write("policy", policy.model_copy(update={"enabled": False}).model_dump())
        marker.unlink()
        sync_dir(data)


if __name__ == "__main__":
    try:
        takeover(Path("/app/backend/data"), Path(os.environ["BACKUP_ROOT"]))
    except (BackupError, OSError, ValueError):
        # 失败时保留私有标记，所有仓库入口都拒绝使用未接管的目录。
        logging.getLogger(__name__).error("原备份仓库接管失败，已暂停备份功能。请核对原密钥和挂载后重启。")
