"""文件功能：飞牛停机后在只读容器中核对仓库归属、托管密钥和恢复点清单。"""

import sys
from pathlib import Path

from app.services.backups.collection import inventory
from app.services.backups.crypto import BackupError
from app.services.backups.vault import Vault


def verify(root: Path, key: Path, repository: str) -> str:
    """不创建锁或改写配置。空仓库必须没有密钥及未知数据。"""
    marker = root / ".wp-repository"
    if marker.is_symlink() or marker.read_text() != repository:
        raise BackupError("备份目录归属异常。")
    if (root / "identity").is_symlink():
        raise BackupError("备份身份文件异常。")
    if not (root / "identity").exists():
        if key.exists() or any(p.name not in {".wp-repository", ".lock"} for p in root.iterdir()):
            raise BackupError("密钥与仓库状态不一致。")
        return "empty"
    if key.is_symlink() or not key.is_file():
        raise BackupError("仓库缺少私有密钥。")
    vault = Vault(root, key)
    ids = inventory(vault) if vault.snapshots.exists() or (root / "snapshot-catalog").exists() else set()
    independent = False
    for sid in ids:
        item = vault.summary(sid)
        vault.index(item)
        independent |= item.mode == "independent"
    if not ids:
        return "pending"
    return "independent" if independent else "lightweight"


if __name__ == "__main__":
    print(verify(Path("/vault"), Path("/private") / sys.argv[2], sys.argv[1]))
