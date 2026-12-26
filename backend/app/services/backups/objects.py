"""文件功能：按数据库引用流式读取本地、私有桶、历史本地及旧字体，校验并去重。"""

import os
import re
from pathlib import Path
from tempfile import NamedTemporaryFile

from app.core.exceptions import AppException
from app.db.backup import missing_candidates
from app.services.asset_storage_drivers import S3StorageDriver
from app.services.object_storage_service import ObjectStorageService

from .crypto import BLOCK, BackupError, Writer, decrypt, sync_dir
from .vault import Vault, safe_name


class MissingSource(BackupError):
    """存储可访问且所有适用来源明确返回缺失，区别于权限和连接异常。"""


def inventory(rows: list[tuple]) -> dict:
    """合并同名引用，拒绝相互矛盾的摘要或大小。"""
    result = {}
    for name, digest, size in rows:
        safe_name(name)
        if not digest and name.startswith("page-screenshots/") and re.fullmatch("[0-9a-f]{64}", Path(name).stem):
            digest = Path(name).stem
        old_hash, old_size = result.get(name, (None, None))
        if (old_hash and digest and old_hash != digest) or (old_size and size and old_size != size):
            raise BackupError(f"同一对象的记录不一致 {name}。")
        result[name] = (digest or old_hash, size or old_size)
    return result


class Source(ObjectStorageService):
    """任务固定同一套有效配置，备份读取不触发旧字体迁移写入。"""

    def __init__(self, settings):
        self.fixed = settings

    @property
    def settings(self):
        return self.fixed

    async def chunks(self, name: str):
        """仅在明确缺失时回退，鉴权失败或流被中断不允许换源拼接。"""
        definitive = True
        if self.driver == "s3":
            started = False
            try:
                async for chunk in self.iter_object_body(name, chunk_size=BLOCK):
                    started = True
                    yield chunk
                return
            except AppException as exc:
                if exc.code != "OBJECT_NOT_FOUND" or started:
                    raise
                # 网关也可能返回 404，只有明确的 NoSuchKey 能触发历史引用确认。
                response = getattr(exc.__cause__, "response", {})
                definitive = response.get("Error", {}).get("Code") == "NoSuchKey"
        # 不创建失联的挂载点，也不能把挂载或权限故障当成对象丢失。
        if not self.local_root.is_dir():
            raise BackupError("对象目录未就绪，请检查存储挂载。")
        local = self.resolve_local_path(name)
        if not local.resolve().is_relative_to(self.local_root.resolve()):
            raise BackupError("对象指向数据目录之外。")
        try:
            local.stat()
        except FileNotFoundError:
            pass
        else:
            with local.open("rb") as file:
                while data := file.read(BLOCK):
                    yield data
            return
        legacy = self.settings.s3_public_bucket
        if (
            self.driver == "s3"
            and legacy
            and name.startswith("assets/")
            and name.lower().endswith(S3StorageDriver.PUBLIC_FONT_SUFFIXES)
        ):
            async for chunk in self.iter_object_body(name, bucket_name=legacy, chunk_size=BLOCK):
                yield chunk
            return
        if not definitive:
            raise BackupError("对象存储未明确返回文件缺失，请核对存储桶。")
        raise MissingSource("源文件不存在。")


class Copier:
    """预复制和停写补齐共享本次已验证内容，缺失或不一致绝不发布。"""

    def __init__(self, vault: Vault, settings, progress):
        self.vault = vault
        self.source = Source(settings)
        self.progress = progress
        self.checked = {}
        self.added = 0

    async def one(self, name, digest, size) -> tuple[str, int]:
        """已知哈希从仓库回读验证，损坏时以正确的源内容原子修复。"""
        if digest and digest not in self.checked:
            path = self.vault.blob(digest)
            if path.is_file():
                try:
                    actual, length = decrypt(path, self.vault.key, "object", self.progress.advance)
                    if actual == digest and length:
                        self.checked[digest] = length
                except BackupError:
                    self.progress.check()
        if digest and digest in self.checked:
            if size is not None and size != self.checked[digest]:
                raise BackupError(f"对象长度不一致 {name}。")
            return digest, self.checked[digest]

        with NamedTemporaryFile(dir=self.vault.root, delete=False, prefix=".writing-") as file:
            tmp = Path(file.name)
            try:
                writer = Writer(file, self.vault.key, "object")
                async for chunk in self.source.chunks(name):
                    self.progress.advance(chunk)
                    writer.write(chunk)
                actual = writer.finish()
                if not writer.size or (digest and digest != actual) or (size is not None and size != writer.size):
                    raise BackupError(f"源文件大小或 SHA256 不一致 {name}。")
                path = self.vault.blob(actual)
                file.flush()
                os.fsync(file.fileno())
                file.close()
                if actual not in self.checked:
                    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                    os.replace(tmp, path)
                    sync_dir(path.parent)
                    sync_dir(self.vault.objects)
                    sync_dir(self.vault.root)
                    self.added += writer.size
                    self.checked[actual] = writer.size
                return actual, writer.size
            finally:
                file.close()
                tmp.unlink(missing_ok=True)

    async def copy(self, rows, *, preliminary=False):
        """预复制跳过无摘要的旧文件和并发消失的对象，正式清单统一复核。"""
        entries = inventory(rows)
        self.progress.begin(
            "在线预复制" if preliminary else "补齐快照文件",
            len(entries),
            sum(size or 0 for _, size in entries.values()),
        )
        result = {}
        for name, (digest, size) in entries.items():
            self.progress.check()
            try:
                if digest or not preliminary:
                    result[name] = await self.one(name, digest, size)
            except (AppException, BackupError, FileNotFoundError) as exc:
                self.progress.check()
                if preliminary and not isinstance(exc, MissingSource):
                    raise BackupError(f"无法预复制 {name}，请核对挂载、权限、文件内容和存储连接。") from exc
                if not preliminary:
                    if isinstance(exc, MissingSource) and digest:
                        self.progress.job.missing = missing_candidates(self.source.settings.database_url, name, digest)
                    raise BackupError(f"读取或校验失败，请核查源文件 {name}。") from exc
            self.progress.done()
        return result
