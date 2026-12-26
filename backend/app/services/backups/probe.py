"""文件功能：重新接入前验证存储读写删除权限，仅使用本次生成的临时对象。"""

import asyncio
import os
from tempfile import NamedTemporaryFile
from uuid import uuid4

from app.services.object_storage_service import ObjectStorageService

from .crypto import BackupError


class ProbeStorage(ObjectStorageService):
    """复用正式客户端配置，避免提前替换全局设置。"""

    def __init__(self, candidate):
        self.candidate = candidate

    @property
    def settings(self):
        """所有操作固定使用已校验的候选配置。"""
        return self.candidate

    def local(self, content):
        """先验证挂载标记，再独占创建并自动移除探针文件。"""
        with NamedTemporaryFile(dir=self.ensure_local_root(), prefix=".wp-probe-") as file:
            file.write(content)
            file.flush()
            os.fsync(file.fileno())
            file.seek(0)
            if file.read() != content:
                raise BackupError("本地存储读写不一致。")

    async def remote(self, content):
        """写入成功后才清理，版本化桶仅删除本次写入的版本。"""
        ref = {"Bucket": self.settings.s3_bucket, "Key": ".wp-probe/" + uuid4().hex}
        async with self._s3_client() as client:
            response = await client.put_object(**ref, Body=content, IfNoneMatch="*")
            if response.get("VersionId"):
                ref["VersionId"] = response["VersionId"]
            try:
                body = (await client.get_object(**ref))["Body"]
                try:
                    if await body.read(len(content) + 1) != content:
                        raise BackupError("对象存储读写不一致。")
                finally:
                    await self._release_s3_body(body)
            finally:
                await client.delete_object(**ref)


async def probe_storage(candidate):
    """验证失败时不写设置，不消耗重新接入资格，不回显敏感连接信息。"""
    storage = ProbeStorage(candidate)
    content = os.urandom(32)
    try:
        async with asyncio.timeout(30):
            if storage.driver == "local":
                await asyncio.to_thread(storage.local, content)
            else:
                await storage.remote(content)
    except Exception as exc:  # 不同驱动的原始错误可能包含凭据
        raise BackupError("新存储读写删除验证失败，原配置未更改，请检查挂载、凭据和权限。") from exc
