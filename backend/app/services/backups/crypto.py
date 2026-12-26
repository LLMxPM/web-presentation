"""文件功能：以流式 AES-GCM 封装不可变对象与元数据，认证上下文绑定用途和身份。"""

import base64
import hashlib
import json
import os
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import BinaryIO

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

BLOCK = 1024 * 1024
MAGIC = b"WPB1"


class BackupError(Exception):
    """允许直接展示给管理员的脱敏错误。"""


class Cancelled(BackupError):
    """仅在安全的协作取消点抛出。"""


def generate_key(path: Path) -> None:
    """CLI 和首次设置共用，独占创建，禁止覆盖既有密钥。"""
    fd = os.open(path, os.O_CREAT | os.O_WRONLY | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "wb") as file:
            file.write(base64.urlsafe_b64encode(os.urandom(32)))
            file.flush()
            os.fsync(file.fileno())
    except OSError:
        path.unlink(missing_ok=True)
        raise
    sync_dir(path.parent)


def read_key(path: Path) -> bytes:
    """恢复密钥独立文件存放，必须是随机生成的 32 字节 Base64。"""
    try:
        key = base64.b64decode(path.read_bytes().strip(), altchars=b"-_", validate=True)
        if len(key) == 32:
            return key
    except (OSError, ValueError):
        pass
    raise BackupError("无法读取 32 字节恢复密钥，请检查 BACKUP_KEY_FILE。")


def sync_dir(path: Path):
    """目录项持久化成功后上层才可发布引用该目录的记录。"""
    if os.name != "nt":
        fd = os.open(path, os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


@contextmanager
def atomic_file(path: Path) -> Iterator[BinaryIO]:
    """同目录写临时文件，刷盘后原子替换，失败或取消不发布半成品。"""
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False, prefix=".writing-") as file:
        temp = Path(file.name)
        try:
            yield file
            file.flush()
            os.fsync(file.fileno())
            file.close()
            os.replace(temp, path)
            sync_dir(path.parent)
        finally:
            file.close()
            temp.unlink(missing_ok=True)


class Writer:
    """流式加密并同步累计明文身份，避免视频、构建包整体进入内存。"""

    def __init__(self, file: BinaryIO, key: bytes, label: str):
        """每次写入使用独立随机 nonce，标签不能在文件间互换。"""
        nonce = os.urandom(12)
        self.file = file
        self.digest = hashlib.sha256()
        self.size = 0
        self.cipher = Cipher(algorithms.AES(key), modes.GCM(nonce)).encryptor()
        self.cipher.authenticate_additional_data(MAGIC + label.encode())
        file.write(MAGIC + nonce)

    def write(self, data: bytes) -> None:
        """输入任意长度的一个明文块。"""
        self.digest.update(data)
        self.size += len(data)
        self.file.write(self.cipher.update(data))

    def finish(self) -> str:
        """尾部写入认证标签并返回明文摘要。"""
        self.file.write(self.cipher.finalize() + self.cipher.tag)
        return self.digest.hexdigest()


def decrypt(path: Path, key: bytes, label: str, output: Callable[[bytes], object]) -> tuple[str, int]:
    """输出只能进入暂存区，全部读完并通过认证后方可使用。"""
    if path.is_symlink() or not path.is_file():
        raise BackupError("仓库文件缺失或类型不安全。")
    digest = hashlib.sha256()
    with path.open("rb") as file:
        header = file.read(16)
        size = file.seek(0, 2) - 32
        if size < 0 or not header.startswith(MAGIC):
            raise BackupError("备份文件头损坏或格式不受支持。")
        file.seek(-16, 2)
        cipher = Cipher(algorithms.AES(key), modes.GCM(header[4:], file.read(16))).decryptor()
        cipher.authenticate_additional_data(MAGIC + label.encode())
        file.seek(16)
        remaining = size
        while remaining:
            data = file.read(min(BLOCK, remaining))
            if not data:
                raise BackupError("备份文件不完整。")
            remaining -= len(data)
            plain = cipher.update(data)
            digest.update(plain)
            output(plain)
        try:
            cipher.finalize()
        except InvalidTag as exc:
            raise BackupError("恢复密钥不匹配或备份文件被修改。") from exc
    return digest.hexdigest(), size


def save_json(path: Path, key: bytes, label: str, data: object) -> None:
    """加密清单、策略及任务记录。"""
    with atomic_file(path) as file:
        writer = Writer(file, key, label)
        writer.write(json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode())
        writer.finish()


def load_json(path: Path, key: bytes, label: str):
    """认证成功后解析 JSON。"""
    raw = bytearray()
    decrypt(path, key, label, raw.extend)
    return json.loads(raw)
