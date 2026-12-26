"""文件功能：独立对象卷的版本定位与 Lite 切换描述，持久化的仅是版本编号。"""

import json
import os
import shutil
from pathlib import Path

from .crypto import BackupError, atomic_file
from .durability import seal, verify_objects
from .historical import current_binding, historical_base
from .lite import directory, volume


def object_base() -> Path | None:
    """只有受管 Lite 才按对象卷根创建配对版本。"""
    base = os.getenv("WP_LITE_OBJECT_BASE")
    return Path(base) if base and volume() else None


def candidate(version: str) -> Path | None:
    """每个独立恢复副本在对象卷上有同名的全新目录。"""
    base = object_base()
    if not base:
        return None
    if not base.is_absolute() or base.is_symlink() or not base.is_dir():
        raise BackupError("对象卷未就绪，无法恢复独立备份。")
    marker = os.getenv("WP_LITE_BASE_MARKER")
    if marker:
        check_marker(base, marker)
    return directory(base, version)


def check_marker(base: Path, expected: str):
    """共享卷的标记只用于验证挂载，绝不参与路径构造。"""
    marker = base / ".wp-ready"
    if (
        marker.is_symlink()
        or not marker.is_file()
        or marker.stat().st_size > 64
        or marker.read_text() != expected
    ):
        raise BackupError("对象卷未就绪或目录与预期实例不符。")


def check_space(target: Path, objects: Path | None, item) -> tuple[int, int]:
    """不同文件系统分别检查容量，同盘时合计数据库暂存和所有对象。"""
    target.parent.mkdir(mode=0o700, exist_ok=True)
    free = shutil.disk_usage(target.parent).free
    required = item.logical_bytes + item.database_bytes
    if objects:
        if objects.exists() or objects.is_symlink():
            raise BackupError("目标对象目录已存在。")
        objects.parent.mkdir(mode=0o700, exist_ok=True)
        available = shutil.disk_usage(objects.parent).free
        if available < item.logical_bytes - item.database_bytes:
            raise BackupError("对象卷空间不足。")
        if objects.parent.stat().st_dev != target.parent.stat().st_dev:
            required = 2 * item.database_bytes
    if free < required:
        raise BackupError("空间不足，请为新副本及临时数据库预留空间。")
    return required, free


def bind_candidate(target: Path, item, objects: Path | None, entries=None, *, historical=None, staged=None):
    """被恢复的数据库不能指定宿主路径。轻量回滚沿用本次启动时的对象版本。"""
    if not volume():
        return
    path = target / "restore-settings.json"
    data = json.loads(path.read_bytes())
    version = (
        os.getenv("WP_LITE_OBJECT_VERSION", "")
        if item.mode == "lightweight"
        else target.name
    )
    if item.mode == "lightweight" and os.getenv("WP_FNOS_INSTANCE"):
        binding = historical or current_binding()
        if historical:
            historical_base(object_base(), binding, os.getenv("WP_FNOS_REPOSITORY"), probe=True)
        data.update(object_instance=binding["instance"], historical=bool(historical))
        version = binding["version"]
    data.update(mode=item.mode, object_version=version, split=object_base() is not None)
    if item.mode == "independent":
        seal(target, entries or {})
        data["object_count"] = len(entries or {})
    if objects:
        stat = objects.stat()
        if objects.is_symlink() or not staged or not os.path.samestat(stat, staged):
            raise BackupError("对象副本在提交时发生变化，已停止绑定。")
        data["object_identity"] = [stat.st_dev, stat.st_ino]
        with atomic_file(objects / ".wp-ready") as file:
            file.write(target.name.encode())
    with atomic_file(path) as file:
        file.write(json.dumps(data).encode())


def bind_environment(env: dict, root: Path, version: str, settings: dict, trial: bool):
    """按私有指针绑定一组目录。旧单卷回滚时允许继续读原数据库版本下的对象。"""
    base = env.get("OBJECT_STORAGE_LOCAL_ROOT")
    if base:
        env["WP_LITE_OBJECT_BASE"] = base
        if env.get("WP_OBJECT_MARKER"):
            env["WP_LITE_BASE_MARKER"] = env["WP_OBJECT_MARKER"]
    if settings.get("split") is not None and settings["split"] != bool(base):
        raise BackupError("对象卷配置与已启用的数据版本不符。")
    if trial and version and settings.get("mode") not in ("independent", "lightweight"):
        raise BackupError("恢复副本缺少有效的存储绑定。")
    light = settings.get("mode") == "lightweight"
    key = settings.get("object_version", version)
    if not light and key != version:
        raise BackupError("独立恢复的数据库与对象版本不匹配。")
    env["WP_LITE_OBJECT_VERSION"] = key
    if light and settings.get("object_instance"):
        instance = settings["object_instance"]
        if not base or not env.get("WP_FNOS_INSTANCE"):
            raise BackupError("该对象目录需要飞牛原实例登记。")
        if instance != env["WP_FNOS_INSTANCE"] or settings.get("historical"):
            base = str(historical_base(
                Path(base), {"instance": instance, "version": key}, env.get("WP_FNOS_REPOSITORY"),
                probe=trial and settings.get("historical", False),
            ))
        env["WP_LITE_OBJECT_INSTANCE"] = instance
        env["WP_OBJECT_MARKER"] = instance
        if settings.get("historical") and env.get("ASSET_STORAGE_DRIVER", "local") != "local":
            raise BackupError("部署环境已锁定其他存储驱动。")
    if base:
        # 启动数据库时不探测离线对象卷，版本号仍由私有目录规则严格校验。
        directory(root, key)
        location = Path(base) / ".wp-versions" / key if key else Path(base)
    else:
        location = directory(Path(base) if base else root, key)
    if base or key != version:
        env["OBJECT_STORAGE_LOCAL_ROOT"] = str(location)
    if base and key:
        env["WP_OBJECT_MARKER"] = key
        if trial and not light:
            check_marker(directory(Path(base), key), key)
    if version and not light:
        if trial and settings.get("mode") == "independent":
            verify_objects(directory(root, version), location, settings["object_count"])
        env["ASSET_STORAGE_DRIVER"] = "local"


def describe_storage(settings) -> str:
    """核对目标仅展示桶或目录尾部，避免泄露连接串、私有路径和凭据。"""
    if settings.asset_storage_driver == "s3":
        name = settings.s3_bucket
        return "S3 · " + (
            name[:2] + "…" + name[-2:] if len(name) > 4 else "已配置的私有桶"
        )
    name = settings.object_storage_local_path.name
    return "本地目录 · …/" + (name[:6] + "…" + name[-4:] if len(name) > 12 else name)
