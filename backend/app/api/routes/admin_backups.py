"""文件功能：限定平台管理员通过内部接口查看和管理备份，禁止远程覆盖恢复。"""

import asyncio
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Request

from app.api.dependencies import require_platform_admin
from app.core.exceptions import AppException
from app.schemas.backup import BackupJob, BackupOverview, BackupPolicy
from app.services.auth_service import AuthContext
from app.services.backups.crypto import BackupError

router = APIRouter()
Admin = Annotated[AuthContext, Depends(require_platform_admin)]
Identifier = Annotated[str, Path(pattern="^[0-9a-f]{32}$")]


@router.get("")
async def overview(request: Request, current: Admin) -> BackupOverview:
    """返回配置、恢复点和任务进度。"""
    return await asyncio.to_thread(request.app.state.backups.overview)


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
