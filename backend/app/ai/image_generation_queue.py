"""文件功能：执行图片生成持久化任务、保存资源、发出进度并自动恢复父智能体运行。"""

from __future__ import annotations

import asyncio
import logging
import time
from contextlib import suppress
from datetime import timedelta

from fastapi import FastAPI
from pydantic_ai import DeferredToolResults
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import selectinload

from app.ai.external_task_control import sync_external_task_from_domain_job
from app.ai.platform_runtime import PlatformAgentRuntimeStore
from app.ai.platform_tools import recoverable_tool_error_result
from app.core.background_loop_guard import BackgroundLoopErrorGuard
from app.core.config import get_settings
from app.core.exceptions import AppException
from app.core.time_utils import utc_now
from app.db import metrics as write_path_metrics
from app.models.ai_agent_attachment import AiAgentImageAttachment
from app.models.ai_agent_runtime import AiAgentRun
from app.models.ai_image_generation import AiImageGenerationJob
from app.models.ai_image_model import AiImageModelConfig
from app.models.asset import WorkspaceAsset
from app.schemas.agent import AgentRunEvent
from app.services.agent_image_attachment_service import AgentImageAttachmentService
from app.services.durable_job_lease_service import (
    build_durable_worker_id,
    claim_pending_jobs,
    renew_running_job_lease,
)
from app.services.image_generation.contracts import ImageProviderResult, ProviderTaskCursor, validate_advanced_options
from app.services.image_generation.registry import get_image_generation_adapter, get_image_model_spec
from app.services.image_generation_adapters import normalize_image_request

logger = logging.getLogger(__name__)
_MAX_ATTEMPTS = 3
_TERMINAL_JOB_STATUSES = frozenset({"succeeded", "failed", "cancelled"})


def _image_lease_seconds() -> int:
    """图片任务租约；纳入 lease ≥ 3×heartbeat 校验口径。"""

    return max(1, int(get_settings().ai_image_generation_lease_seconds))


def _image_heartbeat_seconds() -> int:
    """图片任务心跳。"""

    return max(1, int(get_settings().ai_image_generation_heartbeat_seconds))


def _image_poll_interval() -> float:
    """图片队列轮询间隔。"""

    return max(0.05, float(get_settings().ai_image_generation_poll_interval_seconds))


async def recover_interrupted_image_generation_jobs_on_startup(
    session_factory: async_sessionmaker[AsyncSession],
) -> int:
    """把过期 running 图片任务重排；达到重试上限的任务进入 failed。"""

    now = utc_now()
    async with session_factory() as session:
        jobs = list(
            (await session.scalars(
                select(AiImageGenerationJob).where(
                    AiImageGenerationJob.status == "running",
                    (AiImageGenerationJob.lease_expires_at.is_(None)) | (AiImageGenerationJob.lease_expires_at <= now),
                )
            )).all()
        )
        for job in jobs:
            job.status = "pending" if job.attempt_count < _MAX_ATTEMPTS else "failed"
            job.error_code = None if job.status == "pending" else "AI_IMAGE_GENERATION_INTERRUPTED"
            job.error_message = None if job.status == "pending" else "图片任务多次中断，已停止重试。"
            job.worker_id = None
            job.lease_expires_at = None
            job.heartbeat_at = None
            job.finished_at = utc_now() if job.status == "failed" else None
            await sync_external_task_from_domain_job(session, job=job)
        if jobs:
            await session.commit()
        return len(jobs)


async def run_ai_image_generation_queue_loop(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    app: FastAPI,
) -> None:
    """持续执行图片任务，并为已结束任务恢复对应 deferred tool call。"""

    worker_id = f"ai-image:{build_durable_worker_id()}"
    error_guard = BackgroundLoopErrorGuard(
        loop_name="ai-image-generation-queue",
        base_interval=_image_poll_interval(),
    )
    while True:
        if not get_settings().ai_enabled:
            await asyncio.sleep(2)
            continue
        loop_token = write_path_metrics.bind_loop_name("ai-image-generation-queue")
        tick_started = time.perf_counter()
        try:
            await _cancel_one_waiting_provider_job(session_factory)
            await _promote_due_provider_jobs(session_factory)
            job_id = await _claim_one_job(session_factory, worker_id=worker_id)
            write_path_metrics.record_poll(empty=job_id is None)
            if job_id is not None:
                await _execute_job(session_factory, database_id=job_id, worker_id=worker_id)
            # 终态结果由统一 external coordinator 聚合并回灌模型。
            _ = app
            if job_id is None:
                await recover_interrupted_image_generation_jobs_on_startup(session_factory)
                error_guard.record_success(
                    logger,
                    event="ai.image_generation.queue_recovered",
                    message="图片生成队列循环已恢复。",
                )
                await asyncio.sleep(_image_poll_interval())
            else:
                error_guard.record_success(
                    logger,
                    event="ai.image_generation.queue_recovered",
                    message="图片生成队列循环已恢复。",
                )
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001
            delay = error_guard.record_failure(
                logger,
                exc,
                event="ai.image_generation.queue_error",
                message="图片生成队列循环异常。",
                database_url=get_settings().database_url,
            )
            await asyncio.sleep(delay)
        finally:
            write_path_metrics.record_tick((time.perf_counter() - tick_started) * 1000.0)
            write_path_metrics.reset_loop_name(loop_token)


async def _claim_one_job(session_factory: async_sessionmaker[AsyncSession], *, worker_id: str) -> int | None:
    """通过条件更新原子认领一个 pending 任务，并写入可续期租约。"""

    async with session_factory() as session:
        claimed_ids = await claim_pending_jobs(
            session,
            AiImageGenerationJob,
            worker_id=worker_id,
            limit=1,
            lease_seconds=_image_lease_seconds(),
        )
        if not claimed_ids:
            return None
        job = await session.get(AiImageGenerationJob, claimed_ids[0])
        if job is None:
            return None
        run = await session.get(AiAgentRun, job.run_id)
        if job.cancel_requested_at is not None or run is None or run.cancel_requested_at is not None or run.status in {"cancelled", "failed"}:
            job.status = "cancelled"
            job.cancel_requested_at = job.cancel_requested_at or utc_now()
            job.finished_at = utc_now()
            await sync_external_task_from_domain_job(session, job=job)
            await session.commit()
            return None
        job.progress_json = {"phase": "running", "message": "图片正在生成。"}
        await sync_external_task_from_domain_job(session, job=job)
        await session.commit()
        await _append_progress(session_factory, database_id=job.id, phase="running", message="图片正在生成。")
        return job.id


async def _execute_job(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    database_id: int,
    worker_id: str,
) -> None:
    """调用适配器并把每张结果同时登记为工具附件与工作空间资源。"""

    provider_cursor: ProviderTaskCursor | None = None
    heartbeat_task = asyncio.create_task(
        _renew_lease_loop(session_factory, database_id=database_id, worker_id=worker_id),
        name=f"ai-image-heartbeat-{database_id}",
    )
    try:
        async with session_factory() as session:
            job = await session.scalar(
                select(AiImageGenerationJob).where(
                    AiImageGenerationJob.id == database_id,
                    AiImageGenerationJob.status == "running",
                    AiImageGenerationJob.worker_id == worker_id,
                )
            )
            if job is None:
                return
            config = await session.scalar(
                select(AiImageModelConfig)
                .where(AiImageModelConfig.id == job.model_config_id)
                .options(selectinload(AiImageModelConfig.provider_config))
            )
            if config is None:
                raise RuntimeError("图片生成模型配置不存在。")
            payload = dict(job.request_json or {})
            user_id = job.user_id
            workspace_id = job.workspace_id
            session_id = job.session_id
            attachment_service = AgentImageAttachmentService(session, user_id=user_id)
            references = []
            for attachment_id in payload.get("reference_attachment_ids") or []:
                attachment, content = await attachment_service.read_attachment_content(
                    workspace_id=workspace_id,
                    session_id=session_id,
                    attachment_id=int(attachment_id),
                )
                references.append((attachment.original_name, attachment.content_type, content))
            mask = None
            if payload.get("mask_attachment_id") is not None:
                attachment, content = await attachment_service.read_attachment_content(
                    workspace_id=workspace_id,
                    session_id=session_id,
                    attachment_id=int(payload["mask_attachment_id"]),
                )
                mask = (attachment.original_name, attachment.content_type, content)

            provider_key = str(config.provider_config.provider_key or "").strip()
            model = get_image_model_spec(provider_key, config.model_id)
            advanced_options = validate_advanced_options(model, dict(config.advanced_config_json or {}))
            provider_cursor = _provider_cursor_from_job(job)

        adapter = get_image_generation_adapter(config)
        provider_result = (
            await adapter.resume(config, model, provider_cursor)
            if provider_cursor is not None
            else await adapter.submit(
                config,
                model,
                normalize_image_request(
                    payload,
                    references=references,
                    mask=mask,
                    advanced_options=advanced_options,
                ),
            )
        )
        if provider_result.status == "waiting":
            if provider_result.cursor is None:
                raise AppException(
                    status_code=502,
                    code="AI_IMAGE_PROVIDER_RESPONSE_INVALID",
                    detail="图片供应商返回等待状态但缺少任务标识。",
                )
            await _persist_waiting_provider_result(
                session_factory,
                database_id=database_id,
                worker_id=worker_id,
                result=provider_result,
            )
            return
        generated = provider_result.images
        if not await _renew_owned_lease(session_factory, database_id=database_id, worker_id=worker_id):
            logger.warning(
                "图片生成任务租约已失效，丢弃当前供应商结果。",
                extra={"event": "ai.image_generation.lease_lost", "job_database_id": database_id},
            )
            return
        await _append_progress(session_factory, database_id=database_id, phase="saving", message="正在保存到资源库。")

        async with session_factory() as session:
            job = await session.scalar(
                select(AiImageGenerationJob).where(
                    AiImageGenerationJob.id == database_id,
                    AiImageGenerationJob.status == "running",
                    AiImageGenerationJob.worker_id == worker_id,
                )
            )
            if job is None:
                return
            run = await session.get(AiAgentRun, job.run_id)
            if job.cancel_requested_at is not None or run is None or run.cancel_requested_at is not None:
                job.status = "cancelled"
                job.finished_at = utc_now()
                job.worker_id = None
                job.lease_expires_at = None
                job.progress_json = {"phase": "error", "message": "图片任务已取消。"}
                await sync_external_task_from_domain_job(session, job=job)
                await session.commit()
                return
            attachment_service = AgentImageAttachmentService(session, user_id=job.user_id)
            existing_attachments = list(
                (await session.scalars(
                    select(AiAgentImageAttachment).where(
                        AiAgentImageAttachment.user_id == job.user_id,
                        AiAgentImageAttachment.workspace_id == job.workspace_id,
                        AiAgentImageAttachment.session_id == job.session_id,
                        AiAgentImageAttachment.run_id == job.run_id,
                        AiAgentImageAttachment.tool_call_id == job.tool_call_id,
                        AiAgentImageAttachment.status == "active",
                    )
                )).all()
            )
            existing_by_index = {
                int((attachment.source_payload_json or {}).get("index")): attachment
                for attachment in existing_attachments
                if (attachment.source_payload_json or {}).get("job_id") == job.job_id
                and (attachment.source_payload_json or {}).get("index") is not None
            }
            output_attachments: list[dict[str, object]] = []
            output_assets: list[dict[str, object]] = []
            prefix = str(payload.get("asset_name_prefix") or "generated-image").strip()
            for index, image in enumerate(generated, start=1):
                suffix = _content_suffix(image.content_type)
                stable_name = f"{prefix}-{job.job_id[-8:]}-{index}"
                original_name = f"{stable_name}{suffix}"
                attachment = existing_by_index.get(index)
                if attachment is None:
                    attachment = await attachment_service.register_tool_image(
                        workspace_id=job.workspace_id,
                        session_id=job.session_id,
                        run_id=job.run_id,
                        content=image.content,
                        content_type=image.content_type,
                        original_name=original_name,
                        tool_name="generate_image",
                        tool_call_id=job.tool_call_id,
                        source_payload={"job_id": job.job_id, "index": index},
                        operator_id=job.user_id,
                    )
                if attachment.promoted_asset_id is None:
                    await attachment_service.promote_attachment_to_asset(
                        workspace_id=job.workspace_id,
                        session_id=job.session_id,
                        attachment_id=attachment.id,
                        name=stable_name,
                        description=payload.get("description"),
                        tags=list(payload.get("tags") or []),
                        overwrite=False,
                        operator_id=job.user_id,
                    )
                    await session.refresh(attachment)
                asset = await session.get(WorkspaceAsset, attachment.promoted_asset_id)
                output_attachments.append(
                    {
                        "id": attachment.id,
                        "original_name": attachment.original_name,
                        "content_type": attachment.content_type,
                        "file_size": attachment.file_size,
                        "promoted_asset_id": attachment.promoted_asset_id,
                        "promotion_status": "promoted",
                    }
                )
                if asset is not None:
                    output_assets.append({"id": asset.id, "name": asset.name, "original_name": asset.original_name})
            job = await session.scalar(
                select(AiImageGenerationJob).where(
                    AiImageGenerationJob.id == database_id,
                    AiImageGenerationJob.status == "running",
                    AiImageGenerationJob.worker_id == worker_id,
                )
            )
            if job is None:
                return
            job.status = "succeeded"
            job.provider_status = provider_result.provider_status or "SUCCEEDED"
            job.provider_request_id = provider_result.provider_request_id or job.provider_request_id
            job.result_json = {
                "job_id": job.job_id,
                "status": "succeeded",
                "attachments": output_attachments,
                "assets": output_assets,
                "deleted_assets": [],
                "audit": dict(job.model_snapshot_json or {}),
            }
            job.progress_json = {"phase": "completed", "message": "图片已生成并保存到资源库。"}
            job.finished_at = utc_now()
            job.worker_id = None
            job.lease_expires_at = None
            job.heartbeat_at = None
            await sync_external_task_from_domain_job(session, job=job)
            await session.commit()
        await _append_progress(session_factory, database_id=database_id, phase="completed", message="图片已生成并保存到资源库。")
    except Exception as exc:  # noqa: BLE001
        logger.warning(
            "图片生成任务执行失败。",
            extra={"event": "ai.image_generation.failed", "job_database_id": database_id, "error_type": type(exc).__name__},
        )
        is_retryable_app_error = isinstance(exc, AppException) and bool((exc.data or {}).get("retryable"))
        if is_retryable_app_error and provider_cursor is not None:
            await _persist_waiting_provider_result(
                session_factory,
                database_id=database_id,
                worker_id=worker_id,
                result=ImageProviderResult(status="waiting", cursor=provider_cursor),
            )
            return
        await _mark_job_error(
            session_factory,
            database_id=database_id,
            worker_id=worker_id,
            code=exc.code if isinstance(exc, AppException) else "AI_IMAGE_GENERATION_FAILED",
            message=exc.detail if isinstance(exc, AppException) else "图片供应商调用或结果保存失败。",
            terminal=isinstance(exc, AppException) and not is_retryable_app_error,
        )
    finally:
        heartbeat_task.cancel()
        with suppress(asyncio.CancelledError):
            await heartbeat_task


async def _renew_lease_loop(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    database_id: int,
    worker_id: str,
) -> None:
    """在供应商调用和资源保存期间续租，防止其他进程重复执行同一任务。"""

    while True:
        await asyncio.sleep(_image_heartbeat_seconds())
        if not await _renew_owned_lease(session_factory, database_id=database_id, worker_id=worker_id):
            return


async def _renew_owned_lease(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    database_id: int,
    worker_id: str,
) -> bool:
    """仅为仍由当前 Worker 持有且未过期的任务续租。"""

    async with session_factory() as session:
        return await renew_running_job_lease(
            session,
            AiImageGenerationJob,
            job_id=database_id,
            worker_id=worker_id,
            lease_seconds=_image_lease_seconds(),
        )


def _provider_cursor_from_job(job: AiImageGenerationJob) -> ProviderTaskCursor | None:
    """从稳定列和扩展状态重建供应商游标，供恢复、重试和取消共同使用。"""

    task_id = str(job.provider_task_id or "").strip()
    if not task_id:
        return None
    persisted = dict(job.provider_state_json or {})
    state = {
        key: value
        for key, value in persisted.items()
        if key not in {"poll_count", "next_poll_after_seconds", "cancellable"}
    }
    return ProviderTaskCursor(
        task_id=task_id,
        status=str(job.provider_status or "") or None,
        request_id=str(job.provider_request_id or "") or None,
        state=state,
        next_poll_after_seconds=float(persisted.get("next_poll_after_seconds") or 0) or None,
        cancellable=bool(persisted.get("cancellable")),
    )


async def _persist_waiting_provider_result(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    database_id: int,
    worker_id: str,
    result: ImageProviderResult,
) -> None:
    """持久化外部 task ID 并释放租约，后续轮询不得重复提交。"""

    now = utc_now()
    async with session_factory() as session:
        job = await session.scalar(
            select(AiImageGenerationJob).where(
                AiImageGenerationJob.id == database_id,
                AiImageGenerationJob.status == "running",
                AiImageGenerationJob.worker_id == worker_id,
            )
        )
        if job is None:
            return
        previous_state = dict(job.provider_state_json or {})
        poll_count = int(previous_state.get("poll_count") or 0) + (1 if job.provider_task_id else 0)
        cursor = result.cursor
        if cursor is None:
            raise AppException(status_code=502, code="AI_IMAGE_PROVIDER_RESPONSE_INVALID", detail="等待结果缺少供应商任务游标。")
        delay_seconds = cursor.next_poll_after_seconds
        if delay_seconds is None:
            delay_seconds = min(15, 2 * (2 ** min(poll_count, 3)))
        delay_seconds = min(300, max(1, float(delay_seconds)))
        job.status = "waiting_provider"
        job.provider_task_id = cursor.task_id
        job.provider_status = cursor.status or job.provider_status
        job.provider_request_id = cursor.request_id or job.provider_request_id
        job.provider_state_json = {
            **cursor.state,
            "poll_count": poll_count,
            "next_poll_after_seconds": delay_seconds,
            "cancellable": cursor.cancellable,
        }
        job.submitted_at = job.submitted_at or now
        job.next_poll_at = now + timedelta(seconds=delay_seconds)
        job.attempt_count = 0
        job.worker_id = None
        job.lease_expires_at = None
        job.heartbeat_at = None
        job.progress_json = {"phase": "running", "message": "图片供应商正在处理任务。"}
        await sync_external_task_from_domain_job(session, job=job)
        await session.commit()
    await _append_progress(
        session_factory,
        database_id=database_id,
        phase="running",
        message="图片供应商正在处理任务。",
    )


async def _promote_due_provider_jobs(session_factory: async_sessionmaker[AsyncSession]) -> int:
    """把到期的外部等待任务重新放回 pending，交由统一租约流程认领。空闲态不发 UPDATE。"""

    async with session_factory() as session:
        # 探测与更新共用同一组条件，杜绝谓词漂移导致到期任务永不被提升。
        conditions = (
            AiImageGenerationJob.status == "waiting_provider",
            AiImageGenerationJob.cancel_requested_at.is_(None),
            AiImageGenerationJob.next_poll_at.is_not(None),
            AiImageGenerationJob.next_poll_at <= utc_now(),
        )
        if await session.scalar(select(AiImageGenerationJob.id).where(*conditions).limit(1)) is None:
            return 0
        result = await session.execute(
            update(AiImageGenerationJob)
            .where(*conditions)
            .values(status="pending", next_poll_at=None)
            .execution_options(synchronize_session=False)
        )
        await session.commit()
        return int(result.rowcount or 0)


async def _cancel_one_waiting_provider_job(session_factory: async_sessionmaker[AsyncSession]) -> bool:
    """取消一个已提交供应商且父 run 已停止的等待任务。"""

    async with session_factory() as session:
        job = await session.scalar(
            select(AiImageGenerationJob)
            .where(
                AiImageGenerationJob.status == "waiting_provider",
                AiImageGenerationJob.cancel_requested_at.is_not(None),
            )
            .order_by(AiImageGenerationJob.id.asc())
            .limit(1)
        )
        if job is None:
            return False
        run = await session.get(AiAgentRun, job.run_id)
        should_cancel = bool(job.cancel_requested_at is not None or run is None)
        if not should_cancel:
            return False
        config = await session.scalar(
            select(AiImageModelConfig)
            .where(AiImageModelConfig.id == job.model_config_id)
            .options(selectinload(AiImageModelConfig.provider_config))
        )
        provider_cursor = _provider_cursor_from_job(job)
        job_id = job.id
    if config is not None and provider_cursor is not None and provider_cursor.cancellable:
        with suppress(Exception):
            await get_image_generation_adapter(config).cancel(config, provider_cursor)
    async with session_factory() as session:
        job = await session.get(AiImageGenerationJob, job_id)
        if job is None or job.status != "waiting_provider":
            return False
        job.status = "cancelled"
        job.cancel_requested_at = job.cancel_requested_at or utc_now()
        job.finished_at = utc_now()
        job.next_poll_at = None
        job.progress_json = {"phase": "error", "message": "图片任务已取消。"}
        await sync_external_task_from_domain_job(session, job=job)
        await session.commit()
    await _append_progress(session_factory, database_id=job_id, phase="error", message="图片任务已取消。")
    return True


def _image_deferred_call_ids(payload: object, *, fallback_call_id: str) -> list[str]:
    """从Requirement提取图片调用ID；统一协调器使用同一筛选语义。"""

    if not isinstance(payload, dict) or not isinstance(payload.get("tool_execution"), dict):
        return [fallback_call_id] if fallback_call_id else []
    raw_calls = payload["tool_execution"].get("tool_calls")
    if not isinstance(raw_calls, list):
        return [fallback_call_id] if fallback_call_id else []
    call_ids: list[str] = []
    for raw_call in raw_calls:
        if not isinstance(raw_call, dict):
            continue
        metadata = raw_call.get("metadata")
        kind = str(metadata.get("kind") or "") if isinstance(metadata, dict) else ""
        if kind != "image_generation" and str(raw_call.get("tool_name") or "") != "generate_image":
            continue
        call_id = str(raw_call.get("tool_call_id") or "").strip()
        if call_id and call_id not in call_ids:
            call_ids.append(call_id)
    return call_ids or ([fallback_call_id] if fallback_call_id else [])


def _build_image_deferred_results(
    expected_call_ids: list[str],
    jobs: list[AiImageGenerationJob],
) -> DeferredToolResults | None:
    """构造图片整批结果；仅保留为统一协调器聚合语义的单元测试辅助。"""

    jobs_by_call_id = {job.deferred_tool_call_id: job for job in jobs}
    if any(
        call_id not in jobs_by_call_id
        or jobs_by_call_id[call_id].status not in _TERMINAL_JOB_STATUSES
        for call_id in expected_call_ids
    ):
        return None
    deferred = DeferredToolResults()
    for call_id in expected_call_ids:
        job = jobs_by_call_id[call_id]
        deferred.calls[call_id] = (
            job.result_json
            if job.status == "succeeded"
            else recoverable_tool_error_result(
                code=job.error_code or "AI_IMAGE_GENERATION_FAILED",
                message=job.error_message or "图片生成任务失败。",
                status_code=503,
                hint="请检查视觉模型配置、参考图片或提示词后重试。",
            )
        )
    return deferred


async def _append_progress(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    database_id: int,
    phase: str,
    message: str,
) -> None:
    """写入可由 SSE、快照和历史统一重放的工具进度事件。"""

    with suppress(Exception):
        async with session_factory() as session:
            job = await session.get(AiImageGenerationJob, database_id)
            if job is None:
                return
            run = await session.get(AiAgentRun, job.run_id)
            if run is None:
                return
            job.progress_json = {"phase": phase, "message": message}
            await PlatformAgentRuntimeStore(session, user_id=job.user_id).append_event(
                run,
                AgentRunEvent(
                    event="tool.progress",
                    run_id=job.run_id,
                    session_id=job.session_id,
                    data={
                        "tool_call_id": job.tool_call_id,
                        "tool_name": "generate_image",
                        "job_id": job.job_id,
                        "phase": phase,
                        "message": message,
                    },
                ),
                commit=False,
            )
            await session.commit()


async def _mark_job_error(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    database_id: int,
    worker_id: str,
    code: str,
    message: str,
    terminal: bool = False,
) -> None:
    """按最大重试次数重排或终止失败任务，避免保存供应商 URL 或密钥。"""

    async with session_factory() as session:
        job = await session.get(AiImageGenerationJob, database_id)
        if job is None or job.status != "running" or job.worker_id != worker_id:
            return
        terminal = terminal or job.attempt_count >= _MAX_ATTEMPTS
        job.status = "failed" if terminal else "pending"
        job.error_code = code if terminal else None
        job.error_message = message if terminal else None
        job.progress_json = {
            "phase": "error" if terminal else "queued",
            "message": "图片生成失败。" if terminal else "图片生成暂时失败，正在重试。",
        }
        job.finished_at = utc_now() if terminal else None
        job.worker_id = None
        job.lease_expires_at = None
        await sync_external_task_from_domain_job(session, job=job)
        await session.commit()
    await _append_progress(
        session_factory,
        database_id=database_id,
        phase="error" if terminal else "queued",
        message="图片生成失败。" if terminal else "图片生成暂时失败，正在重试。",
    )


def _content_suffix(content_type: str) -> str:
    """把安全图片 MIME 映射为资源文件扩展名。"""

    return {"image/jpeg": ".jpg", "image/webp": ".webp"}.get(content_type, ".png")
