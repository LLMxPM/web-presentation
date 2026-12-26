"""文件功能：持久化独立恢复目录并在试运行前重新验证候选对象内容。"""

import hashlib
import json
from pathlib import Path

from .crypto import BackupError, atomic_file, sync_dir
from .vault import safe_name

MANIFEST = ".wp-object-manifest.json"


def sync_tree(root: Path):
    """文件已单独刷盘，逐级同步新目录及其在卷上的父目录项。"""
    for child in root.iterdir():
        if child.is_dir():
            sync_tree(child)
    sync_dir(root)


def seal(target: Path, entries: dict):
    """核对依据只保存在私有版本中，不采信可见目录自行提供的文件清单。"""
    with atomic_file(target / MANIFEST) as file:
        file.write(json.dumps(entries).encode())


def verify_objects(target: Path, location: Path, count: int):
    """仅在独立候选首次启用时执行，允许已启用版本后续正常编辑或离线启动。"""
    manifest = target / MANIFEST
    if manifest.is_symlink() or location.is_symlink():
        raise BackupError("候选对象目录或清单异常。")
    entries = json.loads(manifest.read_bytes())
    if not isinstance(entries, dict) or len(entries) != count:
        raise BackupError("候选对象清单无效。")
    for name, (digest, size) in entries.items():
        path = location / safe_name(name)
        if path.resolve(strict=True) != path.absolute() or not path.is_file() or path.stat().st_size != size:
            raise BackupError("候选对象路径或大小不符。")
        with path.open("rb") as file:
            if hashlib.file_digest(file, "sha256").hexdigest() != digest:
                raise BackupError("候选对象内容不符。")
