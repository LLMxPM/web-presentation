"""文件功能：管理备份目录、认证清单、跨进程排他锁、按内容寻址的文件和安全回收。"""

import os
import re
import shutil
from contextlib import contextmanager
from pathlib import Path
from zoneinfo import ZoneInfo

from app.core.config import AppSettings
from app.db.profile import resolve_deployment_profile
from app.schemas.backup import BackupPolicy, BackupSnapshot

from .crypto import BackupError, load_json, read_key, save_json
from .lite import volume

DEFAULT_BACKUP_ROOT = Path("/app/backups")


def safe_name(name: str) -> str:
    """仅接受平台管理的相对对象键，避免恢复时越界或覆盖密钥。"""
    parts = name.split("/")
    if (
        parts[0]
        not in {"assets", "page-screenshots", "build-artifacts", "ai-agent-attachments", "ai-agent-tool-images"}
        or len(parts) < 2
        or any(not part or part in (".", "..") or part.endswith((" ", ".")) for part in parts)
        or "\\" in name
        or ":" in name
        or "\0" in name
    ):
        raise BackupError("发现不安全或未知的对象路径。")
    return name


def expired(snapshots: list[BackupSnapshot], policy: BackupPolicy, zone: ZoneInfo) -> set[str]:
    """分别选取最近 N 个自然日、周、月内各自最新的自动恢复点。"""
    ordered = sorted((s for s in snapshots if s.automatic), key=lambda s: s.created_at, reverse=True)
    remove = {s.id for s in ordered}
    for fmt, limit in (("%Y%m%d", policy.daily), ("%G%V", policy.weekly), ("%Y%m", policy.monthly)):
        periods = set()
        for item in ordered:
            period = item.created_at.astimezone(zone).strftime(fmt)
            if period not in periods and len(periods) < limit:
                periods.add(period)
                remove.discard(item.id)
    return remove


class SetupError(BackupError):
    """以稳定状态区分部署限制、存储故障与密钥异常。"""

    def __init__(self, state: str, message: str):
        super().__init__(message)
        self.state = state


def backup_paths(settings: AppSettings) -> tuple[Path, Path]:
    """统一解析服务端路径，缺少挂载时禁止自行建目录。"""
    if resolve_deployment_profile(settings).multi_process_requested:
        raise SetupError("unsupported", "当前仅支持单进程 Backend，检测到多副本或多进程设置。")
    data = settings.page_screenshot_local_root_path.resolve()
    root = Path(settings.backup_root) if settings.backup_root else DEFAULT_BACKUP_ROOT
    key = Path(settings.backup_key_file) if settings.backup_key_file else (volume() or data) / "backup.key"
    if not root.is_absolute() or not key.is_absolute() or not root.is_dir():
        raise SetupError("storage_unavailable", "未找到独立备份目录，请检查挂载和绝对路径。")
    if (key.parent / ".wp-takeover").exists():
        raise SetupError("key_mismatch", "接管尚未完成，请核对原仓库和私有恢复密钥后重启。")
    if root.is_symlink():
        raise BackupError("备份仓库不可通过软链接挂载。")
    repository = os.getenv("WP_FNOS_REPOSITORY")
    if repository:
        marker = root / ".wp-repository"
        if marker.is_symlink() or not marker.is_file() or marker.read_text() != repository:
            raise BackupError("备份目录与飞牛安装记录不符，已禁用仓库操作。")
    root = root.resolve()
    # 不探测可能离线的对象卷，实际对象读写时另行检查挂载与路径身份。
    objects = Path(os.path.abspath(os.getenv("WP_LITE_OBJECT_BASE") or settings.object_storage_local_path))
    split = settings.object_storage_local_root and (not volume() or os.getenv("WP_LITE_OBJECT_BASE"))
    if split and (key.resolve().is_relative_to(objects) or objects.is_relative_to(data) or data.is_relative_to(objects)):
        raise BackupError("对象卷不能与私有数据或恢复密钥目录重叠。")
    if root.is_relative_to(objects) or objects.is_relative_to(root):
        raise BackupError("请使用与业务数据互相独立的备份目录。")
    if root == root.parent or root.is_relative_to(data) or data.is_relative_to(root):
        raise BackupError("请使用与业务数据互相独立的备份目录。")
    if key.resolve().is_relative_to(root) or (not settings.backup_key_file and key.is_symlink()):
        raise BackupError("恢复密钥位置不安全，请检查部署配置。")
    return root, key


def require_empty(root: Path) -> None:
    """只允许明确的空仓库初始化，不能误认损坏仓库为新目录。"""
    if any(p.name not in {".lock", "lost+found", ".wp-repository"} and not p.name.startswith(".writing-") for p in root.iterdir()):
        raise BackupError("仓库标记缺失，请使用独立空目录或完整备份仓库。")


class Vault:
    """每个独立仓库绑定一个恢复密钥；仅在首次主动写入时初始化。"""

    def __init__(self, root: Path, key_path: Path | bytes):
        """密钥和备份目录不允许嵌套。"""
        self.root = root.resolve()
        if not self.root.is_dir() or self.root == self.root.parent:
            raise BackupError("请预先挂载独立、可写的备份目录。")
        if isinstance(key_path, Path) and key_path.resolve().is_relative_to(self.root):
            raise BackupError("请将恢复密钥放在备份目录以外。")
        try:
            self.key = key_path if isinstance(key_path, bytes) else read_key(key_path)
        except BackupError as exc:
            raise SetupError("key_mismatch", "恢复密钥缺失或无效，请恢复原密钥文件。") from exc
        self.objects = self.root / "objects"
        self.snapshots = self.root / "snapshots"
        if self.objects.is_symlink() or self.snapshots.is_symlink():
            raise BackupError("备份仓库不能使用符号链接子目录。")
        if self.ready:
            try:
                identity = self.read("identity")
            except BackupError as exc:
                raise SetupError("key_mismatch", "密钥不匹配或仓库标记损坏，请核对原仓库和密钥。") from exc
            if identity != "wp-backup-v1":
                raise BackupError("备份格式不支持。")
        else:
            require_empty(self.root)

    @classmethod
    def configured(cls, settings: AppSettings, *, allow_setup: bool = False):
        """显式外部密钥保留旧版行为，托管仓库必须完成首次设置。"""
        root, key = backup_paths(settings)
        if not settings.backup_key_file and not (root / "identity").is_file():
            require_empty(root)
            if key.exists():
                raise BackupError("已存在密钥但仓库为空，请核对原挂载，或显式配置外部密钥。")
            raise SetupError("not_initialized", "备份目录已连接，可开始设置。")
        vault = cls(root, key)
        if not allow_setup and vault.setup_id:
            raise BackupError("请先保存恢复密钥并完成首次备份。")
        return vault

    @property
    def setup_id(self) -> str | None:
        """策略文件原子发布是首次开启的提交点，旧仓库没有设置标记。"""
        if (self.root / "setup").exists() and not (self.root / "policy").exists():
            value = self.read("setup")
            if not isinstance(value, str) or not re.fullmatch("[0-9a-f]{32}", value):
                raise BackupError("备份设置标识无效，请核对仓库。")
            return value
        return None

    @property
    def ready(self) -> bool:
        """没有仓库标识时禁止恢复或删除。"""
        return (self.root / "identity").is_file()

    @staticmethod
    @contextmanager
    def lock(root: Path):
        """系统级非阻塞锁，进程意外退出时自动释放。"""
        if (root / ".lock").is_symlink():
            raise BackupError("仓库锁路径不安全。")
        with (root / ".lock").open("a+b") as file:
            try:
                if os.name == "nt":
                    import msvcrt

                    file.seek(0)
                    msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl

                    fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError as exc:
                raise BackupError("仓库正在使用或挂载目录不支持排他锁。") from exc
            yield

    @contextmanager
    def exclusive(self, *, initialize: bool = False):
        """持锁复核仓库身份，兼容显式指定密钥的空仓库。"""
        with self.lock(self.root):
            if not self.ready:
                if not initialize:
                    raise BackupError("仓库尚未初始化。")
                self.write("identity", "wp-backup-v1")
            elif self.read("identity") != "wp-backup-v1":
                raise BackupError("仓库身份不匹配。")
            yield

    def read(self, name: str):
        """名称为仓库内部固定相对路径或经过验证的恢复点 ID。"""
        return load_json(self.root / name, self.key, name)

    def write(self, name: str, value) -> None:
        """清单和配置总是原子发布。"""
        save_json(self.root / name, self.key, name, value)

    def policy(self) -> BackupPolicy:
        """无策略的仓库默认关闭自动任务。"""
        return (
            BackupPolicy.model_validate(self.read("policy")) if (self.root / "policy").exists() else BackupPolicy()
        )

    def blob(self, digest: str) -> Path:
        """严格限制摘要格式，防止借助清单访问仓库外文件。"""
        if not re.fullmatch("[0-9a-f]{64}", digest):
            raise BackupError("对象摘要格式异常。")
        path = self.objects / digest[:2] / digest
        if path.parent.is_symlink() or path.is_symlink():
            raise BackupError("对象仓库路径不安全。")
        return path

    def summary(self, sid: str) -> BackupSnapshot:
        """公开清单仅在数据和索引都完成后才存在。"""
        if not re.fullmatch("[0-9a-f]{32}", sid):
            raise BackupError("恢复点编号无效。")
        summary = BackupSnapshot.model_validate(self.read(f"snapshots/{sid}.meta"))
        if summary.id != sid:
            raise BackupError("恢复点编号不一致。")
        return summary

    def history(self) -> list[BackupSnapshot]:
        """显式列目录，避免 glob 忽略 NAS 读取错误后把仓库误判为空。"""
        try:
            names = os.listdir(self.snapshots)
        except FileNotFoundError:
            # 新仓库直到首次发布才创建快照目录。
            names = []
        return sorted(
            (self.summary(name[:-5]) for name in names if name.endswith(".meta")),
            key=lambda s: s.created_at,
            reverse=True,
        )

    def index(self, summary: BackupSnapshot) -> dict:
        """验证索引结构，避免回收时漏掉仍被引用的内容。"""
        data = self.read(f"snapshots/{summary.id}.index")
        objects = data["objects"]
        if summary.mode == "lightweight" and (objects or summary.screenshots or summary.builds):
            raise BackupError("轻量回滚点不能携带对象副本。")
        if len(objects) != summary.count:
            raise BackupError("恢复点对象数量不一致。")
        for name, (digest, size) in objects.items():
            safe_name(name)
            if size <= 0 or not self.blob(digest).is_file():
                raise BackupError(f"备份中缺少对象 {name}。")
        return data

    def discard_unpublished(self, sid: str) -> None:
        """任务取消或失败后清除专属暂存文件，未发布的密文保留待人工核对。"""
        if not (self.snapshots / f"{sid}.meta").exists():
            for ext in ("db", "index"):
                (self.snapshots / f"{sid}.{ext}").unlink(missing_ok=True)

    def collect(self, remove: set[str]) -> None:
        """先验证所有保留索引，撤下待删清单后才允许回收无引用的密文。"""
        from .collection import collect

        collect(self, remove)

    def usage(self) -> tuple[int, int]:
        """返回仓库所用字节和当前文件系统剩余字节。"""
        size = 0
        for path in self.root.rglob("*"):
            try:
                if path.is_file():
                    size += path.stat().st_size
            except FileNotFoundError:
                # 并发写临时文件会在目录扫描期间原子改名。
                continue
        return size, shutil.disk_usage(self.root).free
