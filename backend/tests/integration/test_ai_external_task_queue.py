"""文件功能：覆盖统一外部任务协调器的CAS、租约恢复、巡检、补消费与跨Batch推进。"""

from __future__ import annotations

import asyncio
from datetime import timedelta
from types import SimpleNamespace

from httpx import AsyncClient
from fastapi import FastAPI
from pydantic_ai.messages import ToolReturnPart
from pydantic_ai.models.function import DeltaToolCall, FunctionModel
import pytest
from sqlalchemy import event, select
from sqlalchemy.exc import IntegrityError

from app.ai.external_terminal_cleanup import cleanup_terminal_run_external_state
from app.ai.external_task_queue import (
    _claim_ready_batch,
    _continue_batch,
    _heartbeat_batch,
    audit_external_state_consistency,
    recover_external_continuations,
)
from app.ai.platform_runtime import PlatformAgentRuntimeStore
from app.ai.run_write_fence import AgentRunWriteFenceLost, ExternalBatchContinuationWriteFence
from app.ai.session_facade_pydantic import AgentSessionFacade
from app.core.time_utils import utc_now
from app.db.session import get_engine, get_session_factory
from app.models.ai_agent_runtime import AiAgentRequirement, AiAgentRun, AiAgentSession, AiAgentToolCall
from app.models.ai_external_task import AiAgentExternalBatch, AiAgentExternalTask
from app.models.ai_page_mutation import AiPageMutationJob
from app.models.user import User


async def _seed_external_batch(
    client: AsyncClient,
    *,
    suffix: str,
    batch_status: str = "ready",
    requirement_status: str = "pending",
    task_status: str = "succeeded",
    result_json: dict | None = None,
    lease_expired: bool = False,
    run_status: str = "waiting_external",
) -> tuple[str, str, str]:
    """创建一个最小但关联完整的waiting_external运行及统一Batch。"""

    response = await client.post("/api/workspaces", json={"name": f"统一协调器-{suffix}", "status": "active"})
    assert response.status_code == 200
    workspace_id = int(response.json()["id"])
    session_id = f"session-external-{suffix}"
    run_id = f"run-external-{suffix}"
    requirement_id = f"requirement-external-{suffix}"
    batch_id = f"batch-external-{suffix}"
    task_id = f"task-external-{suffix}"
    now = utc_now()
    requirement_payload = {
        "id": requirement_id,
        "kind": "external_job",
        "tool_execution": {"tool_calls": []},
    }
    async with get_session_factory()() as session:
        user = await session.scalar(select(User).where(User.username == "admin"))
        assert user is not None
        session.add(AiAgentSession(
            session_id=session_id,
            agent_id="agent-coordinator",
            user_id=user.id,
            workspace_id=workspace_id,
            focus_mode="follow_route",
            work_scope_mode="workspace",
            allowed_project_ids_json=[],
            metadata_json={},
        ))
        await session.flush()
        session.add(AiAgentRun(
            run_id=run_id,
            session_id=session_id,
            agent_id="agent-coordinator",
            user_id=user.id,
            status=run_status,
            scope_type="workspace",
            workspace_id=workspace_id,
            source="test",
            input_payload_json={"message": "测试统一续跑"},
            message_history_json=[],
            pending_requirement_json=requirement_payload if run_status == "waiting_external" else None,
            updated_at=now - timedelta(minutes=1),
        ))
        await session.flush()
        session.add(AiAgentRequirement(
            requirement_id=requirement_id,
            session_id=session_id,
            run_id=run_id,
            kind="external_job",
            status=requirement_status,
            tool_call_id=f"tool-{suffix}",
            tool_name="create_entity",
            payload_json=requirement_payload,
            resolved_at=now if requirement_status == "resolved" else None,
        ))
        session.add(AiAgentExternalBatch(
            batch_id=batch_id,
            run_id=run_id,
            session_id=session_id,
            requirement_id=requirement_id,
            sequence_no=1,
            status=batch_status,
            worker_id="expired-worker" if batch_status == "resuming" else None,
            lease_generation=3 if batch_status == "resuming" else 0,
            lease_expires_at=(now - timedelta(seconds=1)) if lease_expired else None,
            heartbeat_at=(now - timedelta(minutes=1)) if batch_status == "resuming" else None,
        ))
        await session.flush()
        session.add(AiAgentExternalTask(
            task_id=task_id,
            batch_id=batch_id,
            run_id=run_id,
            session_id=session_id,
            kind="page_mutation",
            tool_call_id=f"tool-{suffix}",
            deferred_tool_call_id=f"raw-{suffix}",
            status=task_status,
            result_json=result_json,
            finished_at=now if task_status in {"succeeded", "failed", "cancelled"} else None,
        ))
        await session.commit()
    return run_id, requirement_id, batch_id


async def test_ready_batch_cas_should_allow_only_one_coordinator(authenticated_client: AsyncClient) -> None:
    """两个协调器并发认领同一Batch时只能一个成功。"""

    _, requirement_id, batch_id = await _seed_external_batch(authenticated_client, suffix="cas")
    results = await asyncio.gather(
        _claim_ready_batch(get_session_factory(), worker_id="coordinator-a"),
        _claim_ready_batch(get_session_factory(), worker_id="coordinator-b"),
    )

    assert sum(item is not None for item in results) == 1
    assert next(item for item in results if item is not None)[0] == batch_id
    async with get_session_factory()() as session:
        batch = await session.get(AiAgentExternalBatch, batch_id)
        requirement = await session.scalar(
            select(AiAgentRequirement).where(AiAgentRequirement.requirement_id == requirement_id)
        )
        assert batch is not None and batch.status == "resuming" and batch.lease_generation == 1
        assert requirement is not None and requirement.status == "resolving"


async def test_external_requirement_unique_index_should_reject_two_active_requirements(
    authenticated_client: AsyncClient,
) -> None:
    """同一父Run不能持久化两个pending/resolving external Requirement。"""

    run_id, _, _ = await _seed_external_batch(authenticated_client, suffix="requirement-unique")
    async with get_session_factory()() as session:
        run = await session.get(AiAgentRun, run_id)
        assert run is not None
        session.add(AiAgentRequirement(
            requirement_id="requirement-external-requirement-unique-2",
            session_id=run.session_id,
            run_id=run_id,
            kind="external_job",
            status="pending",
            tool_call_id="tool-requirement-unique-2",
            tool_name="create_entity",
            payload_json={},
        ))
        with pytest.raises(IntegrityError):
            await session.commit()
        await session.rollback()


async def test_expired_resuming_batch_should_restore_ready_and_requirement_pending(
    authenticated_client: AsyncClient,
) -> None:
    """过期续跑租约必须增加代次，并把Requirement从resolving恢复pending。"""

    _, requirement_id, batch_id = await _seed_external_batch(
        authenticated_client,
        suffix="recover",
        batch_status="resuming",
        requirement_status="resolving",
        lease_expired=True,
    )
    await recover_external_continuations(get_session_factory())

    async with get_session_factory()() as session:
        batch = await session.get(AiAgentExternalBatch, batch_id)
        requirement = await session.scalar(
            select(AiAgentRequirement).where(AiAgentRequirement.requirement_id == requirement_id)
        )
        assert batch is not None and batch.status == "ready" and batch.lease_generation == 4
        assert batch.worker_id is None and batch.lease_expires_at is None
        assert requirement is not None and requirement.status == "pending"


async def test_expired_resuming_batch_should_restore_running_run_to_waiting_external(
    authenticated_client: AsyncClient,
) -> None:
    """续跑租约过期且父Run已进入running时，必须恢复为可重试等待态。"""

    run_id, requirement_id, batch_id = await _seed_external_batch(
        authenticated_client,
        suffix="recover-running",
        batch_status="resuming",
        requirement_status="resolving",
        lease_expired=True,
        run_status="running",
    )
    await recover_external_continuations(get_session_factory())

    async with get_session_factory()() as session:
        run = await session.get(AiAgentRun, run_id)
        requirement = await session.scalar(
            select(AiAgentRequirement).where(AiAgentRequirement.requirement_id == requirement_id)
        )
        batch = await session.get(AiAgentExternalBatch, batch_id)
        assert run is not None and run.status == "waiting_external"
        assert requirement is not None and run.pending_requirement_json == requirement.payload_json
        assert batch is not None and batch.status == "ready"


async def test_expired_resuming_failed_requirement_should_keep_batch_failed(
    authenticated_client: AsyncClient,
) -> None:
    """Requirement已失败时，租约恢复不能把Batch重新排回ready。"""

    _, requirement_id, batch_id = await _seed_external_batch(
        authenticated_client,
        suffix="recover-failed",
        batch_status="resuming",
        requirement_status="failed",
        lease_expired=True,
        run_status="failed",
    )
    await recover_external_continuations(get_session_factory())

    async with get_session_factory()() as session:
        batch = await session.get(AiAgentExternalBatch, batch_id)
        requirement = await session.scalar(
            select(AiAgentRequirement).where(AiAgentRequirement.requirement_id == requirement_id)
        )
        assert batch is not None and batch.status == "failed"
        assert batch.error_code == "AI_EXTERNAL_CONTINUE_FAILED"
        assert batch.worker_id is None and batch.lease_expires_at is None
        assert requirement is not None and requirement.status == "failed"


async def test_ready_batch_audit_should_restore_running_run_to_waiting_external(
    authenticated_client: AsyncClient,
) -> None:
    """ready Batch与active Run不一致时，一致性巡检应恢复统一等待检查点。"""

    run_id, requirement_id, batch_id = await _seed_external_batch(
        authenticated_client,
        suffix="audit-running",
        run_status="running",
    )
    await audit_external_state_consistency(get_session_factory())

    async with get_session_factory()() as session:
        run = await session.get(AiAgentRun, run_id)
        requirement = await session.scalar(
            select(AiAgentRequirement).where(AiAgentRequirement.requirement_id == requirement_id)
        )
        batch = await session.get(AiAgentExternalBatch, batch_id)
        assert run is not None and run.status == "waiting_external"
        assert requirement is not None and run.pending_requirement_json == requirement.payload_json
        assert batch is not None and batch.status == "ready"


async def test_terminal_run_audit_should_cleanup_external_state_in_bulk(authenticated_client: AsyncClient) -> None:
    """终态Run应集合式收敛关联状态，非pending Task只记录取消请求。"""

    pending_run_id, _, pending_batch_id = await _seed_external_batch(
        authenticated_client,
        suffix="terminal-pending",
        run_status="completed",
        batch_status="ready",
        requirement_status="pending",
        task_status="pending",
    )
    running_run_id, _, running_batch_id = await _seed_external_batch(
        authenticated_client,
        suffix="terminal-running",
        run_status="failed",
        batch_status="waiting_tasks",
        requirement_status="resolving",
        task_status="running",
    )
    async with get_session_factory()() as session:
        for run_id, suffix, status in (
            (pending_run_id, "terminal-pending", "running"),
            (running_run_id, "terminal-running", "waiting_external"),
        ):
            run = await session.get(AiAgentRun, run_id)
            assert run is not None
            session.add(AiAgentToolCall(
                session_id=run.session_id,
                run_id=run_id,
                tool_call_id=f"tool-call-{suffix}",
                tool_name="create_entity",
                status=status,
            ))
        await session.commit()

    await audit_external_state_consistency(get_session_factory())

    async with get_session_factory()() as session:
        pending_task = await session.scalar(
            select(AiAgentExternalTask).where(AiAgentExternalTask.run_id == pending_run_id)
        )
        running_task = await session.scalar(
            select(AiAgentExternalTask).where(AiAgentExternalTask.run_id == running_run_id)
        )
        pending_batch = await session.get(AiAgentExternalBatch, pending_batch_id)
        running_batch = await session.get(AiAgentExternalBatch, running_batch_id)
        requirements = list(
            (
                await session.scalars(
                    select(AiAgentRequirement).where(
                        AiAgentRequirement.run_id.in_((pending_run_id, running_run_id))
                    )
                )
            ).all()
        )
        tool_calls = list(
            (
                await session.scalars(
                    select(AiAgentToolCall).where(
                        AiAgentToolCall.run_id.in_((pending_run_id, running_run_id))
                    )
                )
            ).all()
        )
        assert pending_task is not None and pending_task.status == "cancelled"
        assert pending_task.cancel_requested_at is not None and pending_task.finished_at is not None
        assert running_task is not None and running_task.status == "running"
        assert running_task.cancel_requested_at is not None and running_task.finished_at is None
        assert pending_batch is not None and pending_batch.status == "cancelled"
        assert running_batch is not None and running_batch.status == "cancelled"
        assert {item.status for item in requirements} == {"cancelled"}
        assert {item.status for item in tool_calls} == {"cancelled"}
        assert {item.message for item in tool_calls} == {"父级运行已终态。"}

        repeated = await cleanup_terminal_run_external_state(session, now=utc_now())
        assert repeated.tasks == 0
        assert repeated.batches == 0
        assert repeated.requirements == 0
        assert repeated.tool_calls == 0


async def test_terminal_run_audit_should_preserve_active_resuming_batch(authenticated_client: AsyncClient) -> None:
    """终态Run仍有有效续跑租约时，关联状态必须完整保留给持租约协调器。"""

    run_id, requirement_id, batch_id = await _seed_external_batch(
        authenticated_client,
        suffix="terminal-active-lease",
        run_status="completed",
        batch_status="resuming",
        requirement_status="resolving",
        task_status="running",
    )
    async with get_session_factory()() as session:
        batch = await session.get(AiAgentExternalBatch, batch_id)
        run = await session.get(AiAgentRun, run_id)
        assert batch is not None and run is not None
        batch.lease_expires_at = utc_now() + timedelta(minutes=5)
        session.add(AiAgentToolCall(
            session_id=run.session_id,
            run_id=run_id,
            tool_call_id="tool-call-terminal-active-lease",
            tool_name="create_entity",
            status="waiting_external",
        ))
        await session.commit()

    await audit_external_state_consistency(get_session_factory())

    async with get_session_factory()() as session:
        batch = await session.get(AiAgentExternalBatch, batch_id)
        requirement = await session.scalar(
            select(AiAgentRequirement).where(AiAgentRequirement.requirement_id == requirement_id)
        )
        task = await session.scalar(select(AiAgentExternalTask).where(AiAgentExternalTask.run_id == run_id))
        tool_call = await session.scalar(select(AiAgentToolCall).where(AiAgentToolCall.run_id == run_id))
        assert batch is not None and batch.status == "resuming"
        assert requirement is not None and requirement.status == "resolving"
        assert task is not None and task.status == "running" and task.cancel_requested_at is None
        assert tool_call is not None and tool_call.status == "waiting_external"


async def test_terminal_cleanup_sql_shape_should_be_constant_and_skip_large_run_columns(
    authenticated_client: AsyncClient,
) -> None:
    """终态清理只能执行固定数量的集合式UPDATE，不能读取Run历史大字段。"""

    run_ids: list[str] = []
    for index in range(3):
        run_id, _, _ = await _seed_external_batch(
            authenticated_client,
            suffix=f"terminal-sql-shape-{index}",
            run_status="completed",
            batch_status="completed",
            requirement_status="resolved",
            task_status="succeeded",
        )
        run_ids.append(run_id)
    async with get_session_factory()() as session:
        runs = list((await session.scalars(select(AiAgentRun).where(AiAgentRun.run_id.in_(run_ids)))).all())
        for run in runs:
            run.message_history_json = [{"role": "user", "content": "大字段" * 100_000}]
            run.input_payload_json = {"message": "输入" * 10_000}
        await session.commit()

    statements: list[str] = []

    def capture_statement(_connection, _cursor, statement, _parameters, _context, _executemany) -> None:  # noqa: ANN001
        """记录清理函数发出的SQL，用于约束查询数量和字段投影。"""

        statements.append(str(statement))

    engine = get_engine().sync_engine
    event.listen(engine, "before_cursor_execute", capture_statement)
    try:
        async with get_session_factory()() as session:
            await cleanup_terminal_run_external_state(session, now=utc_now())
    finally:
        event.remove(engine, "before_cursor_execute", capture_statement)

    update_statements = [item for item in statements if item.lstrip().upper().startswith("UPDATE")]
    select_statements = [item for item in statements if item.lstrip().upper().startswith("SELECT")]
    normalized_sql = "\n".join(statements).lower()
    # 空闲免写：本用例 seed 已全部终态，命中集为空时不得发 UPDATE，
    # 但四类目标的探测 SELECT 数量必须恒定，否则说明谓词被改漏。
    assert len(update_statements) == 0
    assert len(select_statements) == 4
    assert "message_history_json" not in normalized_sql
    assert "input_payload_json" not in normalized_sql
    assert "result_json" not in normalized_sql


async def test_expired_resuming_batch_with_resolved_requirement_should_finish_consumption(
    authenticated_client: AsyncClient,
) -> None:
    """模型历史已提交但收尾丢失时应补消费，不能再次续跑。"""

    _, _, batch_id = await _seed_external_batch(
        authenticated_client,
        suffix="consume",
        batch_status="resuming",
        requirement_status="resolved",
        result_json={"success": True, "page_id": 8, "diagnostics": "large"},
        lease_expired=True,
    )
    await recover_external_continuations(get_session_factory())

    async with get_session_factory()() as session:
        batch = await session.get(AiAgentExternalBatch, batch_id)
        task = await session.scalar(select(AiAgentExternalTask).where(AiAgentExternalTask.batch_id == batch_id))
        assert batch is not None and batch.status == "completed"
        assert task is not None and task.result_json is None and task.result_consumed_at is not None
        assert task.result_summary_json["page_id"] == 8


async def test_waiting_external_orphan_should_fail_consistency_audit(authenticated_client: AsyncClient) -> None:
    """超过grace且缺少Requirement的waiting_external Run必须确定失败。"""

    run_id, requirement_id, batch_id = await _seed_external_batch(authenticated_client, suffix="orphan")
    async with get_session_factory()() as session:
        requirement = await session.scalar(
            select(AiAgentRequirement).where(AiAgentRequirement.requirement_id == requirement_id)
        )
        await session.delete(requirement)
        await session.commit()
    await audit_external_state_consistency(get_session_factory())

    async with get_session_factory()() as session:
        run = await session.get(AiAgentRun, run_id)
        assert run is not None and run.status == "failed"
        assert run.error_code == "AI_EXTERNAL_STATE_INCONSISTENT"


async def test_stale_continuation_fence_should_reject_late_write(authenticated_client: AsyncClient) -> None:
    """Batch被新协调器认领后，旧租约代次不得继续写入。"""

    _, _, batch_id = await _seed_external_batch(authenticated_client, suffix="fence")
    claimed = await _claim_ready_batch(get_session_factory(), worker_id="new-owner")
    assert claimed == (batch_id, 1)
    stale = ExternalBatchContinuationWriteFence(batch_id=batch_id, worker_id="old-owner", lease_generation=0)
    async with get_session_factory()() as session:
        with pytest.raises(AgentRunWriteFenceLost):
            await stale.ensure_owned(session, now=utc_now())


async def test_completed_old_batch_should_not_block_next_batch_claim(authenticated_client: AsyncClient) -> None:
    """旧Batch完成后，同一Run的新外部阶段仍应被统一协调器认领。"""

    run_id, old_requirement_id, old_batch_id = await _seed_external_batch(authenticated_client, suffix="next")
    assert await _claim_ready_batch(get_session_factory(), worker_id="first-owner") == (old_batch_id, 1)
    async with get_session_factory()() as session:
        old_batch = await session.get(AiAgentExternalBatch, old_batch_id)
        old_requirement = await session.scalar(
            select(AiAgentRequirement).where(AiAgentRequirement.requirement_id == old_requirement_id)
        )
        assert old_batch is not None and old_requirement is not None
        old_batch.status = "completed"
        old_requirement.status = "resolved"
        new_requirement_id = "requirement-external-next-2"
        session.add(AiAgentRequirement(
            requirement_id=new_requirement_id,
            session_id=old_batch.session_id,
            run_id=run_id,
            kind="external_job",
            status="pending",
            tool_call_id="tool-next-2",
            tool_name="generate_image",
            payload_json={},
        ))
        session.add(AiAgentExternalBatch(
            batch_id="batch-external-next-2",
            run_id=run_id,
            session_id=old_batch.session_id,
            requirement_id=new_requirement_id,
            sequence_no=2,
            status="ready",
        ))
        await session.flush()
        session.add(AiAgentExternalTask(
            task_id="task-external-next-2",
            batch_id="batch-external-next-2",
            run_id=run_id,
            session_id=old_batch.session_id,
            kind="image_generation",
            tool_call_id="tool-next-2",
            deferred_tool_call_id="raw-next-2",
            status="succeeded",
            result_json={"success": True},
            finished_at=utc_now(),
        ))
        await session.commit()

    assert await _claim_ready_batch(get_session_factory(), worker_id="second-owner") == (
        "batch-external-next-2",
        1,
    )


async def test_real_continuation_handoff_should_resolve_old_requirement_before_next_batch(
    authenticated_client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """续跑产生下一批任务时，旧Requirement必须先终态化且新Batch只能在旧Batch收尾后认领。"""

    run_id, old_requirement_id, old_batch_id = await _seed_external_batch(
        authenticated_client,
        suffix="real-handoff",
        result_json={"success": True, "component_id": 88},
    )
    assert await _claim_ready_batch(get_session_factory(), worker_id="handoff-owner") == (old_batch_id, 1)

    async def fake_continue(self, **kwargs):
        """模拟模型消费旧结果后，在同一提交中创建下一外部等待阶段。"""

        assert kwargs["requirement_id"] == old_requirement_id
        now = utc_now()
        old_requirement = await self._session.scalar(
            select(AiAgentRequirement).where(AiAgentRequirement.requirement_id == old_requirement_id)
        )
        run = await self._session.get(AiAgentRun, run_id)
        assert old_requirement is not None and run is not None
        old_requirement.status = "resolved"
        old_requirement.resolved_at = now
        new_requirement_id = "requirement-external-real-handoff-2"
        run.status = "waiting_external"
        run.pending_requirement_json = {"id": new_requirement_id, "kind": "external_job"}
        self._session.add(AiAgentRequirement(
            requirement_id=new_requirement_id,
            session_id=run.session_id,
            run_id=run_id,
            kind="external_job",
            status="pending",
            tool_call_id="tool-real-handoff-2",
            tool_name="create_entity",
            payload_json={},
        ))
        self._session.add(AiAgentExternalBatch(
            batch_id="batch-external-real-handoff-2",
            run_id=run_id,
            session_id=run.session_id,
            requirement_id=new_requirement_id,
            sequence_no=2,
            status="ready",
        ))
        await self._session.flush()
        self._session.add(AiAgentExternalTask(
            task_id="task-external-real-handoff-2",
            batch_id="batch-external-real-handoff-2",
            run_id=run_id,
            session_id=run.session_id,
            kind="page_mutation",
            tool_call_id="tool-real-handoff-2",
            deferred_tool_call_id="raw-real-handoff-2",
            status="succeeded",
            result_json={"success": True, "page_id": 9},
            finished_at=now,
        ))
        await self._session.commit()
        # 旧Batch仍为resuming时，即使新Batch已经ready，也不得并发认领同一Run。
        assert await _claim_ready_batch(get_session_factory(), worker_id="too-early-owner") is None
        return "waiting_external"

    monkeypatch.setattr(
        "app.ai.external_task_queue.AgentSessionFacade.continue_external_job_to_store",
        fake_continue,
    )
    await _continue_batch(
        get_session_factory(),
        app=FastAPI(),
        batch_id=old_batch_id,
        worker_id="handoff-owner",
        lease_generation=1,
    )

    async with get_session_factory()() as session:
        old_batch = await session.get(AiAgentExternalBatch, old_batch_id)
        old_requirement = await session.scalar(
            select(AiAgentRequirement).where(AiAgentRequirement.requirement_id == old_requirement_id)
        )
        old_task = await session.scalar(
            select(AiAgentExternalTask).where(AiAgentExternalTask.batch_id == old_batch_id)
        )
        assert old_batch is not None and old_batch.status == "completed"
        assert old_requirement is not None and old_requirement.status == "resolved"
        assert old_task is not None and old_task.result_json is None and old_task.result_consumed_at is not None

    assert await _claim_ready_batch(get_session_factory(), worker_id="next-owner") == (
        "batch-external-real-handoff-2",
        1,
    )


async def test_failed_continuation_should_keep_full_task_result(
    authenticated_client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """模型未形成消费提交点而失败时，Batch失败但完整外部结果必须保留。"""

    run_id, requirement_id, batch_id = await _seed_external_batch(
        authenticated_client,
        suffix="continue-failed",
        result_json={"success": True, "diagnostics": "full-result"},
    )
    assert await _claim_ready_batch(get_session_factory(), worker_id="failed-owner") == (batch_id, 1)

    async def fake_continue(self, **kwargs):
        """模拟首个续跑模型响应落库前失败。"""

        requirement = await self._session.scalar(
            select(AiAgentRequirement).where(AiAgentRequirement.requirement_id == kwargs["requirement_id"])
        )
        run = await self._session.get(AiAgentRun, run_id)
        assert requirement is not None and run is not None
        requirement.status = "failed"
        requirement.resolved_at = utc_now()
        run.status = "failed"
        run.error_code = "AI_RUN_FAILED"
        await self._session.commit()
        return "failed"

    monkeypatch.setattr(
        "app.ai.external_task_queue.AgentSessionFacade.continue_external_job_to_store",
        fake_continue,
    )
    await _continue_batch(
        get_session_factory(),
        app=FastAPI(),
        batch_id=batch_id,
        worker_id="failed-owner",
        lease_generation=1,
    )

    async with get_session_factory()() as session:
        batch = await session.get(AiAgentExternalBatch, batch_id)
        task = await session.scalar(select(AiAgentExternalTask).where(AiAgentExternalTask.batch_id == batch_id))
        assert batch is not None and batch.status == "failed"
        assert task is not None and task.result_json == {"success": True, "diagnostics": "full-result"}
        assert task.result_consumed_at is None


async def test_tool_failure_after_external_resume_should_close_running_call(
    authenticated_client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """消费组件结果后，真实页面工具失败应同时结束工具和 Run。"""

    from app.main import create_app

    suffix = "failing-tool-after-resume"
    page_call_id = "create-page-without-project"
    component_call_id = f"raw-{suffix}"
    component_result = {"success": True, "component_id": 88}
    run_id, requirement_id, batch_id = await _seed_external_batch(
        authenticated_client, suffix=suffix, result_json=component_result,
    )
    async with get_session_factory()() as session:
        requirement = await session.scalar(
            select(AiAgentRequirement).where(AiAgentRequirement.requirement_id == requirement_id)
        )
        task = await session.scalar(select(AiAgentExternalTask).where(AiAgentExternalTask.batch_id == batch_id))
        assert requirement is not None and task is not None
        requirement.payload_json = {
            **requirement.payload_json,
            "tool_execution": {"tool_calls": [{
                "tool_name": "create_entity",
                "tool_call_id": component_call_id,
                "tool_args": {"resource_type": "component", "mode": "new", "payload": {}},
            }]},
        }
        task.kind = "component_mutation"
        await session.commit()

    async def model_stream(messages, _info):
        """模拟模型收到组件结果后错误调用仅适用于焦点项目的页面工具。"""

        assert any(
            isinstance(part, ToolReturnPart) and part.tool_call_id == component_call_id
            and part.content == component_result
            for part in messages[-1].parts
        )
        yield {0: DeltaToolCall(
            name="create_project_page",
            json_args='{"title":"封面","page_content":"<template><div>封面</div></template>"}',
            tool_call_id=page_call_id,
        )}

    async def resolve_test_model_config(self, **_kwargs):
        """提供测试模型配置，续跑使用真实工具和真实写围栏。"""

        return SimpleNamespace(supports_image_input=False)

    def resolve_test_model(self, _config):
        """用固定流替代外部模型请求。"""

        return FunctionModel(stream_function=model_stream), {}, {}

    monkeypatch.setattr(AgentSessionFacade, "resolve_run_llm_config", resolve_test_model_config)
    monkeypatch.setattr(AgentSessionFacade, "_resolve_execution_model_pair", resolve_test_model)
    assert await _claim_ready_batch(get_session_factory(), worker_id="failing-tool-owner") == (batch_id, 1)
    await _continue_batch(
        get_session_factory(), app=create_app(), batch_id=batch_id, worker_id="failing-tool-owner", lease_generation=1,
    )

    async with get_session_factory()() as session:
        run = await session.get(AiAgentRun, run_id)
        assert run is not None and run.status == "failed"
        assert run.error_code == "AI_TOOL_SCOPE_REQUIRED"
        assert run.finished_at is not None
        store = PlatformAgentRuntimeStore(session, user_id=run.user_id)
        events = await store.replay_events(run_id=run_id, event_index=-1)
        assert [item.event for item in events if item.data.get("tool_call_id") == page_call_id] == [
            "tool.started", "tool.error",
        ]
        assert [item.event for item in events if item.event == "run.error"] == ["run.error"]
        assert events[-1].event == "run.error"
        tool_call = await session.scalar(
            select(AiAgentToolCall).where(
                AiAgentToolCall.run_id == run_id, AiAgentToolCall.tool_call_id == page_call_id,
            )
        )
        assert tool_call is not None and tool_call.status == "interrupted"
        timeline = await store.build_timeline_items(session_id=run.session_id)
        tool = next(item.tool for item in timeline if item.tool and item.tool.tool_call_id == page_call_id)
        assert tool.status == "interrupted"
        assert await session.scalar(select(AiPageMutationJob).where(AiPageMutationJob.run_id == run_id)) is None
        batch = await session.get(AiAgentExternalBatch, batch_id)
        task = await session.scalar(select(AiAgentExternalTask).where(AiAgentExternalTask.batch_id == batch_id))
        assert batch is not None and batch.status == "completed"
        assert task is not None and task.result_consumed_at is not None


@pytest.mark.parametrize("cancel_requested", [False, True], ids=["stale-lease", "cancel-requested"])
async def test_external_resume_should_reject_unauthorized_terminal_write(
    authenticated_client: AsyncClient, cancel_requested: bool,
) -> None:
    """旧租约或用户取消必须阻止续跑写失败，保留原运行和工具状态。"""

    suffix = f"blocked-terminal-{cancel_requested}"
    run_id, _, batch_id = await _seed_external_batch(authenticated_client, suffix=suffix)
    worker_id = "terminal-write-owner"
    assert await _claim_ready_batch(get_session_factory(), worker_id=worker_id) == (batch_id, 1)
    async with get_session_factory()() as session:
        run = await session.get(AiAgentRun, run_id)
        assert run is not None
        run.status = "cancelling" if cancel_requested else "running"
        run.cancel_requested_at = utc_now() if cancel_requested else None
        session.add(AiAgentToolCall(
            session_id=run.session_id, run_id=run_id, tool_call_id="in-flight",
            tool_name="create_project_page", status="running",
        ))
        await session.commit()

        fence = ExternalBatchContinuationWriteFence(batch_id, worker_id, 1 if cancel_requested else 0)
        store = PlatformAgentRuntimeStore(session, user_id=run.user_id, write_fence=fence)
        with pytest.raises(AgentRunWriteFenceLost):
            await store.mark_terminal(run, status="failed", error_code="AI_TOOL_SCOPE_REQUIRED")
        await session.rollback()

    async with get_session_factory()() as session:
        run = await session.get(AiAgentRun, run_id)
        assert run is not None and run.status == ("cancelling" if cancel_requested else "running")
        assert run.error_code is None
        tool_call = await session.scalar(select(AiAgentToolCall).where(AiAgentToolCall.run_id == run_id))
        assert tool_call is not None and tool_call.status == "running"
        store = PlatformAgentRuntimeStore(session, user_id=run.user_id)
        assert await store.replay_events(run_id=run_id, event_index=-1) == []


async def test_batch_heartbeat_loss_should_signal_continuation_cancel(
    authenticated_client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """续租CAS失败必须设置lease_lost，供协调器主动取消模型调用。"""

    _, _, batch_id = await _seed_external_batch(authenticated_client, suffix="heartbeat")
    monkeypatch.setattr(
        "app.ai.external_task_queue.get_settings",
        lambda: SimpleNamespace(durable_job_heartbeat_seconds=1, durable_job_lease_seconds=3),
    )
    lease_lost = asyncio.Event()
    stale = ExternalBatchContinuationWriteFence(batch_id=batch_id, worker_id="nobody", lease_generation=99)
    heartbeat = asyncio.create_task(
        _heartbeat_batch(get_session_factory(), fence=stale, lease_lost=lease_lost)
    )
    await asyncio.wait_for(lease_lost.wait(), timeout=2)
    await heartbeat
    assert lease_lost.is_set()


async def test_heartbeat_loss_should_actively_cancel_model_continuation(
    authenticated_client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """心跳报告租约丢失后，协调器应立即取消尚未完成的模型调用。"""

    _, _, batch_id = await _seed_external_batch(authenticated_client, suffix="cancel-model")
    claimed = await _claim_ready_batch(get_session_factory(), worker_id="cancel-owner")
    assert claimed == (batch_id, 1)
    model_started = asyncio.Event()
    model_cancelled = asyncio.Event()

    async def fake_heartbeat(session_factory, *, fence, lease_lost):
        _ = session_factory, fence
        await model_started.wait()
        lease_lost.set()

    async def fake_continue(self, **kwargs):
        _ = self, kwargs
        model_started.set()
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            model_cancelled.set()
            raise

    monkeypatch.setattr("app.ai.external_task_queue._heartbeat_batch", fake_heartbeat)
    monkeypatch.setattr(
        "app.ai.external_task_queue.AgentSessionFacade.continue_external_job_to_store",
        fake_continue,
    )

    await asyncio.wait_for(
        _continue_batch(
            get_session_factory(),
            app=FastAPI(),
            batch_id=batch_id,
            worker_id="cancel-owner",
            lease_generation=1,
        ),
        timeout=2,
    )

    assert model_cancelled.is_set()
