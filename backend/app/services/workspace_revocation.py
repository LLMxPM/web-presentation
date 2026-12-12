"""文件功能：在角色、账号或空间变更的同一事务中作废任务租约，重新加入不恢复旧任务。"""

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AppException
from app.core.time_utils import utc_now
from app.db.tx import acquire_row_write_lock
from app.models.ai_agent_runtime import AiAgentRun as Run, AiAgentRequirement, AiAgentToolCall
from app.models.ai_external_task import AiAgentExternalBatch as Batch, AiAgentExternalTask
from app.models.ai_image_generation import AiImageGenerationJob
from app.models.ai_page_mutation import AiPageMutationJob
from app.models.api_mutation_job import ApiMutationJob as Mutation
from app.models.asset_render_hint_backfill_job import AssetRenderHintBackfillJob as Hint
from app.models.page_screenshot_job import PageScreenshotJob as Shot
from app.models.project_build_job import ProjectBuildJob as Build
from app.models.workspace import Project

CODE = "WORKSPACE_ACCESS_CHANGED"
MESSAGE = "工作空间授权已变化，原任务已停止。"
ACTIVE = ("pending", "running")


async def change_requester(session: AsyncSession, job: Shot, uid: int | None, *,
                           remove: bool = False, revoke: bool = False) -> bool:
    """锁住去重行再增减订阅。返回是否应取消整个任务，空用户仅用于整空间撤权。"""
    if uid is None and not revoke:
        return False
    await acquire_row_write_lock(session, Shot, job.id)
    await session.refresh(job)
    if job.status not in ACTIVE:
        return False
    ids = set(job.requesters or ([job.created_by] if job.created_by is not None else []))
    if remove:
        if uid is None:
            ids.clear()
        elif uid not in ids:
            if revoke:
                return False
            raise AppException(403, "WORKSPACE_ACTION_DENIED", "只能取消自己的截图请求。")
        else:
            ids.remove(uid)
    elif uid is not None:
        ids.add(uid)
    job.requesters = sorted(ids)
    if ids and job.created_by not in ids:
        job.created_by = min(ids)
    return not ids


async def revoke_jobs(session: AsyncSession, *, wid: int | None = None, uid: int | None = None) -> None:
    """调用者已锁定账号或空间。按发起人收敛非终态任务，后台持有的旧 CAS 条件立即失效。"""
    if wid is None and uid is None:
        raise ValueError("需要指定账号或工作空间")
    now = utc_now()

    def scope(model):
        """构建按项目反查空间，其他任务直接按所属空间收敛。"""
        criteria = []
        if wid is not None:
            criteria.append(model.project_id.in_(select(Project.id).where(Project.workspace_id == wid))
                            if model is Build else model.workspace_id == wid)
        if uid is not None and model is not Shot:
            criteria.append((model.user_id if model is Run else model.created_by) == uid)
        return criteria

    stopped = dict(status="cancelled", finished_at=now, error_code=CODE, error_message=MESSAGE)
    released = dict(worker_id=None, lease_expires_at=None)
    run_ids = list(await session.scalars(update(Run).where(*scope(Run),
        Run.status.not_in(("completed", "failed", "cancelled"))).values(
        **stopped, process_owner=None, cancel_requested_at=now, pending_requirement_json=None).returning(Run.run_id)))
    if run_ids:
        for model in (AiImageGenerationJob, AiPageMutationJob, AiAgentExternalTask):
            await session.execute(update(model).where(model.run_id.in_(run_ids),
                model.status.in_((*ACTIVE, "waiting_provider"))).values(**stopped, **released, cancel_requested_at=now))
        await session.execute(update(Batch).where(Batch.run_id.in_(run_ids),
            Batch.status.in_(("collecting", "waiting_tasks", "ready", "resuming"))).values(**stopped, **released))
        await session.execute(update(AiAgentRequirement).where(AiAgentRequirement.run_id.in_(run_ids),
            AiAgentRequirement.status.in_(("pending", "resolving"))).values(status="cancelled", resolved_at=now))
        await session.execute(update(AiAgentToolCall).where(AiAgentToolCall.run_id.in_(run_ids),
            AiAgentToolCall.status.in_(("running", "waiting_external", "pending"))).values(status="cancelled", message=MESSAGE))

    await session.execute(update(Mutation).where(*scope(Mutation), Mutation.status.in_(ACTIVE)).values(
        **released, status="canceled", cancel_requested_at=now, finished_at=now, last_error_code=CODE,
        error_json={"code": CODE, "message": MESSAGE}, lease_generation=Mutation.lease_generation + 1))
    releases = await session.scalars(update(Build).where(*scope(Build), Build.status.in_(ACTIVE)).values(
        status="failed", finished_at=now, attempt_id=None, lease_owner=None, lease_expires_at=None,
        error_message=MESSAGE).returning(Build.snapshot_release_id).execution_options(synchronize_session=False))
    keys = [str(key) for key in releases if key is not None]
    if keys:
        from app.services.asset_binding_service import AssetBindingService, OWNER_KIND_RELEASE

        await AssetBindingService(session).release_owners(OWNER_KIND_RELEASE, keys)
    await session.execute(update(Hint).where(*scope(Hint), Hint.status.in_(ACTIVE)).values(
        **stopped, **released, cancel_requested_at=now))
    shots = await session.scalars(select(Shot).where(*scope(Shot), Shot.status.in_(ACTIVE)).order_by(Shot.id))
    for job in shots:
        if uid is not None and uid not in (job.requesters or [job.created_by]):
            continue
        if await change_requester(session, job, uid, remove=True, revoke=True):
            await session.execute(update(Shot).where(Shot.id == job.id, Shot.status.in_(ACTIVE)).values(
                **stopped, **released, cancel_requested_at=now))
    await session.flush()
