"""文件功能：持久化 Lite 数据卷的活动版本和待切换记录，业务请求无权指定路径。"""

import asyncio
import json
import os
import re
from pathlib import Path

from .crypto import BackupError, atomic_file


def volume() -> Path | None:
    """仅 Lite 入口管理的标准布局提供自动切换。"""
    value = os.environ.get("WP_LITE_VOLUME")
    return Path(value) if value else None


def directory(root: Path, version: str) -> Path:
    """空标识保留历史卷根布局，其他版本只能指向同卷私有目录。"""
    if version == "":
        return root
    if not re.fullmatch("[a-f0-9]{32}", version):
        raise BackupError("无效的数据版本。")
    path = root / ".wp-versions" / version
    if path.parent.is_symlink() or path.is_symlink():
        raise BackupError("恢复目标目录不安全。")
    return path


def state(root: Path) -> dict:
    """缺少记录代表尚未切换，损坏指针不得回退到空库。"""
    path = root / ".wp-active.json"
    if path.is_symlink():
        raise BackupError("活动版本记录不可为符号链接。")
    if not path.exists():
        if any(os.path.lexists(root / name) for name in (".wp-versions", ".wp-ever-active", ".wp-active.copy.json")):
            raise BackupError("活动版本指针缺失，请停机核对版本和指针副本。")
        return {"active": ""}
    current = json.loads(path.read_bytes())
    for name in ("active", "previous", "pending"):
        if name == "active" or name in current:
            directory(root, current[name])
    return current


def publish(root: Path, record: dict):
    """先持久化防回退标记，再提交主指针。副本仅用于停机人工核对。"""
    directory(root, record["active"])
    if not (root / ".wp-ever-active").exists():
        with atomic_file(root / ".wp-ever-active") as file:
            file.write(b"1")
    for name in (".wp-active.json", ".wp-active.copy.json"):
        with atomic_file(root / name) as file:
            file.write(json.dumps(record).encode())
            if os.name == "posix" and os.getenv("WP_FNOS_UID") and os.geteuid() == 0:
                os.fchown(file.fileno(), int(os.environ["WP_FNOS_UID"]), int(os.environ["WP_FNOS_GID"]))


def supported(settings, *, lightweight: bool = False) -> bool:
    """目标只能接管本进程正在使用的默认数据库和本地存储。"""
    root = volume()
    if not root or (not lightweight and settings.asset_storage_driver != "local"):
        return False
    data = directory(root, state(root)["active"])
    return (
        settings.page_screenshot_local_root_path.resolve() == data.resolve()
        and settings.database_url == f"sqlite+aiosqlite:///{data}/web_presentation.db"
    )


def request_activation(settings, version: str, *, lightweight: bool = False):
    """已排空业务后写入切换意图，旧进程不能自行替换数据库。"""
    root = volume()
    if not root or not supported(settings, lightweight=lightweight):
        raise BackupError("此部署未启用 Lite 自动切换。")
    current = state(root)
    if current.get("pending") or version == current["active"]:
        raise BackupError("切换状态已变化。")
    publish(root, {"active": current["active"], "previous": current.get("previous", ""), "pending": version})


def outcome() -> dict:
    """仅公开最近完成的切换标识与结果。"""
    root = volume()
    current = state(root) if root else {}
    if current.get("result"):
        return {"restore_id": current["id"], "restore_result": current["result"]}
    return {}


def trial_pending() -> bool:
    """试运行仅开放健康探针，已提交后不再读取指针。"""
    version = os.environ.get("WP_LITE_TRIAL")
    if not version:
        return False
    root = volume()
    if not root or state(root)["active"] != version:
        return True
    os.environ.pop("WP_LITE_TRIAL", None)
    return False


def start_when_active(coroutine, *, name):
    """候选实例通过全组就绪检查后才运行后台队列。"""
    if not trial_pending():
        return asyncio.create_task(coroutine, name=name)

    async def gated():
        """回退时关闭尚未启动的业务协程。"""
        try:
            while trial_pending():
                await asyncio.sleep(0.25)
        except BaseException:
            coroutine.close()
            raise
        return await coroutine

    return asyncio.create_task(gated(), name=name)
