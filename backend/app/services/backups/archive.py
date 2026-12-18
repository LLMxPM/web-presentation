"""文件功能：按单一恢复点流式导出密文 ZIP64，导入时仅重建受约束的隔离仓库。"""

import os
import re
import shutil
import stat
from io import FileIO
from pathlib import Path
from zipfile import ZIP_STORED, ZipFile

from .crypto import BLOCK, BackupError, atomic_file
from .engine import validate
from .vault import Vault

SNAPSHOT = re.compile(r"snapshots/([0-9a-f]{32})\.(db|index|meta)")
OBJECT = re.compile(r"objects/([0-9a-f]{2})/\1[0-9a-f]{62}")
MAX_ENTRIES = 500_000
MAX_PACKAGE = 512 * 1024**3


class ArchiveReader(FileIO):
    """在 ZIP 解析器分配中央目录之前限制单次读取，防止伪造超大目录。"""

    def read(self, size=-1):
        """尾部搜索可能使用无长度读取，此时按实际剩余字节判断。"""
        bounded = size if size >= 0 else os.fstat(self.fileno()).st_size - self.tell()
        if bounded > 128 * BLOCK:
            raise BackupError("备份包目录超出限制。")
        return super().read(size)


def members(vault: Vault, item) -> set[str]:
    """按内容摘要去重，不复制密钥、调度信息、历史任务或其他恢复点。"""
    paths = {"identity", *(f"snapshots/{item.id}.{ext}" for ext in ("db", "index", "meta"))}
    for digest, _ in vault.index(item)["objects"].values():
        paths.add(f"objects/{digest[:2]}/{digest}")
    return paths


def copy_blocks(source, output, progress):
    """所有读写按块检查取消信号。"""
    while chunk := source.read(BLOCK):
        progress.advance(chunk)
        output.write(chunk)
    progress.done()


def export_archive(vault: Vault, item, path: Path, progress):
    """在仓库锁内回读并打包，原子发布后下载不再占用仓库锁。"""
    paths = sorted(members(vault, item))
    if any((vault.root / name).is_symlink() for name in paths):
        raise BackupError("恢复点含不安全的链接。")
    size = sum((vault.root / name).stat().st_size for name in paths)
    bound = size + 512 * len(paths) + 1024
    if (
        bound > MAX_PACKAGE
        or len(paths) > MAX_ENTRIES
        or (vault.snapshots / f"{item.id}.index").stat().st_size > 128 * BLOCK
    ):
        raise BackupError("恢复点超过单包限制，请离线复制完整仓库。")
    if shutil.disk_usage(path.parent).free < bound:
        raise BackupError("生成下载包所需的临时空间不足。")
    validate(vault, item, progress)
    progress.begin("打包加密备份", len(paths), size)
    with atomic_file(path) as file, ZipFile(file, "w", allowZip64=True) as archive:
        for name in paths:
            with (vault.root / name).open("rb") as source, archive.open(name, "w", force_zip64=True) as dest:
                copy_blocks(source, dest, progress)
        progress.check()


def unpack_archive(package: Path, destination: Path, progress) -> set[str]:
    """只接受平台生成的无压缩布局，先验证完整目录，再独占创建普通文件。"""
    destination.mkdir(mode=0o700)
    limit = package.stat().st_size
    if shutil.disk_usage(destination).free < limit:
        raise BackupError("展开备份的暂存空间不足。")
    with ArchiveReader(package, "rb") as source, ZipFile(source) as archive:
        entries = archive.infolist()
        names = set()
        ids = set()
        size = 0
        if len(entries) > MAX_ENTRIES:
            raise BackupError("备份条目过多。")
        for entry in entries:
            name = entry.filename
            snapshot = SNAPSHOT.fullmatch(name)
            if snapshot:
                ids.add(snapshot[1])
            elif name != "identity" and not OBJECT.fullmatch(name):
                raise BackupError("备份包有未允许的路径。")
            size += entry.file_size
            if (
                name != entry.orig_filename
                or name in names
                or entry.flag_bits & 1
                or stat.S_IFMT(entry.external_attr >> 16) not in (0, stat.S_IFREG)
                or entry.compress_type != ZIP_STORED
                or entry.file_size != entry.compress_size
                or size > limit
                or len(ids) > 1
                or (name == "identity" or name.endswith(".meta"))
                and entry.file_size > BLOCK
                or name.endswith(".index")
                and entry.file_size > 128 * BLOCK
            ):
                raise BackupError("备份包存在重复、异常或不支持的条目。")
            names.add(name)
        if len(ids) != 1 or "identity" not in names:
            raise BackupError("需要包含一个完整恢复点的加密备份包。")
        progress.begin("读取加密备份包", len(entries), size)
        for entry in entries:
            target = destination / entry.filename
            target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            with archive.open(entry) as src, target.open("xb") as dst:
                copy_blocks(src, dst, progress)
    return names
