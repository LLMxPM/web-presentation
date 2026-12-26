"""文件功能：仅为飞牛本机仓库提供可选的原对象目录接管，索引中不存路径和凭据。"""

import os
import re
from pathlib import Path

from .crypto import BackupError
from .lite import directory

LEDGER = Path("/fnos/.wp-layout")


def current_binding() -> dict:
    """只读进程已有的版本标识，轻量备份不要求共享盘在线。"""
    return {
        "instance": os.getenv("WP_LITE_OBJECT_INSTANCE") or os.getenv("WP_FNOS_INSTANCE", ""),
        "version": os.getenv("WP_LITE_OBJECT_VERSION", ""),
    }


def registered(binding, repository) -> bool:
    """私有登记同时绑定原实例与当前仓库，不接受外部包声明的宿主位置。"""
    if not isinstance(binding, dict) or not repository:
        return False
    instance, version = binding.get("instance"), binding.get("version")
    if not isinstance(instance, str) or not re.fullmatch("[a-f0-9]{32}", instance):
        return False
    if not isinstance(version, str) or (version and not re.fullmatch("[a-f0-9]{32}", version)):
        return False
    record = LEDGER / f"owner-{instance}"
    try:
        return not record.is_symlink() and record.read_text().strip() == repository
    except (OSError, ValueError):
        return False


def historical_base(base: Path, binding: dict, repository: str, *, probe: bool) -> Path:
    """显式选择时核对原目录身份，普通重启及默认轻量回滚不访问对象盘。"""
    from .layout import check_marker

    if not registered(binding, repository):
        raise BackupError("原对象目录未登记在此备份仓库。")
    instance, version = binding["instance"], binding["version"]
    root = base.parent / instance
    if probe:
        ledger = LEDGER / f"objects-{instance}"
        stat = root.stat()
        if root.is_symlink() or ledger.is_symlink() or ledger.read_text().strip() != f"{stat.st_dev}:{stat.st_ino}":
            raise BackupError("原对象目录与登记身份不符。")
        check_marker(root, instance)
        if version:
            check_marker(directory(root, version), version)
    return root
