"""文件功能：在对象写锁内比较客户端读到的版本，分别保护页面源码、元数据和其他覆盖操作。"""

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AppException
from app.db.tx import acquire_row_write_lock
from app.models.workspace import Project, Workspace


async def require_baseline(session: AsyncSession, workspace_id: int | None, supplied: object, field: str) -> None:
    """个人空间兼容旧调用。首次协作与旧保存并发时，提交围栏再次判断是否已经共享。"""
    if supplied is not None or not workspace_id:
        return
    started = await session.scalar(select(Workspace.collaboration_started_at).where(Workspace.id == workspace_id))
    if started:
        raise AppException(409, "EDIT_BASE_REQUIRED", "缺少编辑基线，请重新打开并核对最新内容。",
                           data={"field": field})
    session.info.setdefault("unversioned_workspaces", set()).add(workspace_id)


async def check_edit(session: AsyncSession, entity, field: str, expected: int | None, *,
                     advance: bool = True, locked: bool = False) -> None:
    """先取得实体写锁，再比较同一事务内的最新值。调用者负责权限和最终提交。"""
    await require_baseline(session, entity.workspace_id, expected, field)
    model = type(entity)
    if not locked:
        await acquire_row_write_lock(session, model, entity.id)
    current = await session.scalar(select(getattr(model, field)).where(model.id == entity.id))
    if current is None or (expected is not None and (current != expected or getattr(entity, field) != current)):
        raise AppException(409, "EDIT_CONFLICT", "其他人已保存新版本，请保留本地修改并比较最新内容。",
                           data={"id": entity.id, "field": field, "current": current, "expected": expected})
    if advance:
        setattr(entity, field, current + 1)


async def advance_routes(session: AsyncSession, project) -> None:
    """页面归档、删除和追加绑定使旧的完整路由树过期。"""
    await session.execute(update(Project).where(Project.id == project.id)
                          .values(routes_revision=Project.routes_revision + 1))
