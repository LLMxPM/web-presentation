"""文件功能：限定平台管理员通过内部接口查看和管理备份，禁止远程覆盖恢复。"""

import asyncio
from typing import Annotated
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, Path, Request, Response

from app.api.business_origin import trusted_business_origins
from app.api.dependencies import require_platform_admin
from app.core.exceptions import AppException
from app.core.security import verify_password
from app.schemas.backup import (
    BackupActivation,
    BackupJob,
    BackupKeyRequest,
    BackupOverview,
    BackupPolicy,
)
from app.services.auth_service import AuthContext
from app.services.backups.crypto import BackupError

router = APIRouter()
Admin = Annotated[AuthContext, Depends(require_platform_admin)]
Identifier = Annotated[str, Path(pattern="^[0-9a-f]{32}$")]


@router.get("")
async def overview(request: Request, current: Admin) -> BackupOverview:
    """返回配置、恢复点和任务进度。"""
    return await asyncio.to_thread(request.app.state.backups.overview)


@router.post("/check")
async def check(request: Request, current: Admin) -> BackupOverview:
    """主动检测挂载、排他锁、刷盘和原子改名。"""
    return await _call(request.app.state.backups.setup(False, str(current.user.id)))


@router.post("/initialize")
async def initialize(request: Request, current: Admin) -> BackupOverview:
    """在已挂载的独立空目录中初始化托管备份。"""
    return await _call(request.app.state.backups.setup(True, str(current.user.id)))


@router.post(
    "/recovery-key/download",
    response_class=Response,
    responses={200: {"content": {"application/octet-stream": {"schema": {"type": "string", "format": "binary"}}}}},
)
async def download_key(request: Request, payload: BackupKeyRequest, current: Admin) -> Response:
    """只向受信 HTTPS 或本机回环页面返回首次密钥，反向代理须配置公开业务源。"""
    origin = request.headers.get("origin", "").lower()
    parsed = urlsplit(origin)
    if origin not in trusted_business_origins() or (
        parsed.scheme != "https" and parsed.hostname not in {"localhost", "127.0.0.1", "::1"}
    ):
        raise AppException(403, "BACKUP_INSECURE_ORIGIN", "请通过受信 HTTPS 或本机回环地址下载密钥。")
    if not await asyncio.to_thread(verify_password, payload.password.get_secret_value(), current.user.password_hash):
        raise AppException(403, "BACKUP_INVALID_PASSWORD", "当前管理员密码不正确。")
    content = await _call(request.app.state.backups.download_key(str(current.user.id)))
    return Response(content, media_type="application/octet-stream", headers={
        "Cache-Control": "no-store", "Content-Disposition": 'attachment; filename="backup.key"',
        "X-Content-Type-Options": "nosniff",
    })


@router.post("/enable", status_code=202)
async def enable(request: Request, payload: BackupActivation, current: Admin) -> BackupJob:
    """绑定本次设置，首次快照验证成功后保存计划。"""
    return await _call(request.app.state.backups.start("create", str(current.user.id), activation=payload))


@router.put("/policy")
async def update_policy(request: Request, payload: BackupPolicy, current: Admin) -> BackupPolicy:
    """更新仓库的执行时间和保留策略。"""
    return await _call(request.app.state.backups.save(payload, str(current.user.id)))


@router.post("/snapshots", status_code=202)
async def create_snapshot(request: Request, current: Admin) -> BackupJob:
    """手动创建一个不会自动过期的恢复点。"""
    return await _call(request.app.state.backups.start("create", str(current.user.id)))


@router.post("/snapshots/{sid}/verify", status_code=202)
async def verify_snapshot(request: Request, sid: Identifier, current: Admin) -> BackupJob:
    """启动全量回读及恢复版本预检。"""
    return await _call(request.app.state.backups.start("verify", str(current.user.id), sid))


@router.delete("/snapshots/{sid}", status_code=202)
async def delete_snapshot(request: Request, sid: Identifier, current: Admin) -> BackupJob:
    """删除单个恢复点及不再被引用的文件。"""
    return await _call(request.app.state.backups.start("delete", str(current.user.id), sid))


@router.post("/jobs/{job_id}/cancel")
async def cancel(request: Request, job_id: Identifier, current: Admin) -> BackupJob:
    """按任务编号协作取消。"""
    try:
        return request.app.state.backups.stop(job_id, str(current.user.id))
    except BackupError as exc:
        raise AppException(409, "BACKUP_CONFLICT", str(exc)) from exc


async def _call(operation):
    """仅透出已脱敏的错误，避免泄漏部署路径和服务凭证。"""
    try:
        return await operation
    except BackupError as exc:
        raise AppException(409, "BACKUP_CONFLICT", str(exc)) from exc
    except (OSError, ValueError) as exc:
        raise AppException(503, "BACKUP_UNAVAILABLE", "仓库不可用，请检查挂载和权限。") from exc
