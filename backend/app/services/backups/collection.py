"""文件功能：核对恢复点文件组，延迟回收已明确撤销且无人引用的密文。"""

import os
import re

from app.core.time_utils import utc_now

from .crypto import BackupError, sync_dir

GRACE_SECONDS = 86400


def inventory(vault):
    """只接受完整三件套。目录漏列、异常文件或重复列项均中止回收。"""
    groups = {}
    for name in os.listdir(vault.snapshots):
        match = re.fullmatch(r"([0-9a-f]{32})\.(meta|db|index)", name)
        path = vault.snapshots / name
        if not match or path.is_symlink() or not path.is_file():
            raise BackupError("恢复点文件异常，已停止清理。")
        sid, kind = match.groups()
        group = groups.setdefault(sid, set())
        if kind in group:
            raise BackupError("恢复点重复，已停止清理。")
        group.add(kind)
    if any(group != {"db", "index", "meta"} for group in groups.values()):
        raise BackupError("恢复点文件组不完整，已停止清理。请先找回缺失的清单或数据。")
    known = vault.root / "snapshot-catalog"
    if known.is_symlink() or (known.exists() and not set(vault.read("snapshot-catalog")).issubset(groups)):
        raise BackupError("仓库登记的恢复点缺失，已停止清理。请核对挂载及仓库文件。")
    return set(groups)


def collect(vault, remove):
    """持仓库锁调用。只回收明确删除过的恢复点所引用的对象，不遍历推断孤儿。"""
    ids = inventory(vault)
    if not ids or not remove.issubset(ids):
        raise BackupError("无法确认恢复点清单，已停止清理。")
    live, retired = set(), set()
    for sid in ids:
        refs = vault.index(vault.summary(sid))["objects"].values()
        (retired if sid in remove else live).update(ref[0] for ref in refs)
    queue = vault.read("pending-gc") if (vault.root / "pending-gc").exists() else {}
    now = int(utc_now().timestamp())
    for digest in live:
        queue.pop(digest, None)
    # 新撤销的对象即使曾排队也重新计时。故障时宁可多留副本。
    for digest in retired - live:
        queue[digest] = now + GRACE_SECONDS
    if inventory(vault) != ids:
        raise BackupError("恢复点目录已变化，已停止清理。")
    # 即使挂载同时漏列整组文件，也必须核对上次完整登记。只允许显式撤销缩小集合。
    vault.write("snapshot-catalog", sorted(ids - remove))
    if remove:
        vault.write("pending-gc", queue)
        for sid in remove:
            for ext in ("meta", "index", "db"):
                (vault.snapshots / f"{sid}.{ext}").unlink()
        sync_dir(vault.snapshots)
    if inventory(vault) != ids - remove:
        raise BackupError("恢复点目录已变化，已停止清理。")
    for digest, deadline in list(queue.items()):
        if now >= deadline and digest not in live:
            vault.blob(digest).unlink(missing_ok=True)
            del queue[digest]
    if queue or (vault.root / "pending-gc").exists():
        vault.write("pending-gc", queue)
