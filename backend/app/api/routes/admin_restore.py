"""文件功能：平台管理员独占的恢复会话，支持分片导入、预检、恢复、取消及 Lite 启用。"""

from fastapi import APIRouter, Request

from app.core.exceptions import AppException
from app.core.security import hash_session_token
from app.schemas.restore import (
    RestoreConfirmation,
    RestoreExecution,
    RestoreKey,
    RestoreSource,
    RestoreStatus,
)

from .admin_backups import Admin, Identifier, _call, confirm_admin

router = APIRouter()


def owner(current: Admin) -> str:
    """使用当前登录会话的单向摘要绑定所有步骤。"""
    return hash_session_token(current.session_token)


@router.post("", status_code=201)
async def begin(request: Request, payload: RestoreSource, current: Admin) -> RestoreStatus:
    """选择仓库恢复点或建立单个加密文件上传。"""
    return await _call(request.app.state.backups.restores.begin(payload, owner(current), str(current.user.id)))


@router.get("/{rid}")
async def inspect_restore(request: Request, rid: Identifier, current: Admin) -> RestoreStatus:
    """仅当前会话可读进度与待确认标识。"""
    return request.app.state.backups.restores.view(owner(current), rid)


@router.put(
    "/{rid}/parts/{number}",
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {"application/octet-stream": {"schema": {"type": "string", "format": "binary"}}},
        }
    },
)
async def part(request: Request, rid: Identifier, number: int, current: Admin) -> RestoreStatus:
    """限制单次请求内存，不能依赖代理或声明长度。"""
    sessions = request.app.state.backups.restores
    limit = sessions.lookup(owner(current), rid).part_size
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > limit:
            raise AppException(413, "RESTORE_PART_TOO_LARGE", "分片超过限制。")
        data.extend(chunk)
    return await _call(sessions.upload(owner(current), rid, number, data, request.headers.get("x-part-sha256")))


@router.post("/{rid}/preflight", status_code=202)
async def preflight(request: Request, rid: Identifier, payload: RestoreKey, current: Admin) -> RestoreStatus:
    """异步认证索引、数据库和文件，不改写业务数据。"""
    key = payload.key.get_secret_value() if payload.key else None
    return await _call(request.app.state.backups.restores.advance(owner(current), rid, "checking", secret=key))


@router.post("/{rid}/execute", status_code=202)
async def execute(
    request: Request, rid: Identifier, payload: RestoreExecution, current: Admin
) -> RestoreStatus:
    """确认后生成新副本。"""
    await confirm_admin(request, current, payload)
    return await _call(
        request.app.state.backups.restores.advance(owner(current), rid, "restoring", payload.confirmation,
                                                   use_historical=payload.use_historical)
    )


@router.post("/{rid}/activate", status_code=202)
async def activate(
    request: Request, rid: Identifier, payload: RestoreConfirmation, current: Admin
) -> RestoreStatus:
    """再次认证后请求 Lite 入口排空和切换。"""
    await confirm_admin(request, current, payload)
    return await _call(
        request.app.state.backups.restores.advance(owner(current), rid, "activating", payload.confirmation)
    )


@router.post("/{rid}/cancel", status_code=202)
async def cancel(request: Request, rid: Identifier, current: Admin) -> RestoreStatus:
    """切换前允许取消或丢弃未启用副本。"""
    return await _call(request.app.state.backups.restores.advance(owner(current), rid, "cancel"))
