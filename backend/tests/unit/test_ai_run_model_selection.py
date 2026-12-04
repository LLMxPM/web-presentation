"""文件功能：验证新 run 模型覆盖、既有 run 模型快照恢复及活跃任务删除保护。"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from app.ai.chat_model_types import ResolvedChatModel
from app.ai.model_budget import derive_model_run_budget
from app.ai.session_facade_pydantic import AgentSessionFacade
from app.core.exceptions import AppException
from app.services.ai_chat_config_service import AiChatConfigService
from app.services.ai_chat_runtime_service import AiChatRuntimeService


def _resolved_model(*, config_id: int = 7, model_id: str = "current-model") -> ResolvedChatModel:
    """构造不可变聊天模型解析桩。"""

    return ResolvedChatModel(
        id=config_id,
        scope="personal",
        name="当前模型",
        status="active",
        provider_config_id=3,
        provider_config_name="OpenAI 连接",
        provider_key="openai",
        provider_name="OpenAI",
        provider_status="active",
        base_url="https://api.openai.com/v1",
        api_key_ciphertext=None,
        model_id=model_id,
        protocol_key="openai_chat",
        catalog_version="v1",
        capability={"supports_tool_call": True, "supports_image_input": False},
        advanced_config={},
        budget=derive_model_run_budget(128_000, provider_output_limit=16_000),
    )


@pytest.mark.asyncio
async def test_new_run_should_prefer_requested_llm_config() -> None:
    """显式选择模型时不应继续读取会话默认模型。"""

    facade = object.__new__(AgentSessionFacade)
    requested_model = _resolved_model(config_id=9)
    calls: list[tuple[int, str | None]] = []

    class FakeRuntimeService:
        async def resolve_selectable_active_model(self, config_id: int, *, slot: str | None = None) -> ResolvedChatModel:
            calls.append((config_id, slot))
            return requested_model

    facade._chat_runtime_service = lambda: FakeRuntimeService()  # type: ignore[method-assign]
    resolved = await facade.resolve_new_run_llm_config(
        session_id="session-1",
        agent_id="agent-coordinator",
        slot="agent_coordinator",
        requested_llm_config_id=9,
    )

    assert resolved is requested_model
    assert calls == [(9, "agent_coordinator")]


@pytest.mark.asyncio
async def test_existing_run_should_restore_snapshot_parameters() -> None:
    """暂停续跑应固定启动时模型参数，而不是读取后来编辑后的值。"""

    current = _resolved_model(config_id=9, model_id="edited-model")
    service = object.__new__(AiChatRuntimeService)

    async def fake_resolve(config_id: int, *, slot: str | None = None) -> ResolvedChatModel:
        assert config_id == 9
        assert slot == "agent_coordinator"
        return current

    service.resolve_selectable_active_model = fake_resolve  # type: ignore[method-assign]

    facade = object.__new__(AgentSessionFacade)
    facade._chat_runtime_service = lambda: service  # type: ignore[method-assign]
    run_model = SimpleNamespace(
        run_id="run-1",
        session_id="session-1",
        agent_id="agent-coordinator",
        llm_config_id=9,
        llm_config_snapshot_json={
            "model_id": "original-model",
            "protocol_key": "openai_chat",
            "max_output_tokens": 8_000,
            "advanced_config_json": {"temperature": 0.2},
        },
    )

    resolved = await facade.resolve_run_llm_config(
        run_model=run_model,
        slot="agent_coordinator",
    )

    assert resolved.model_id == "original-model"
    assert resolved.request_output_tokens == 8_000
    assert resolved.advanced_config_json == {"temperature": 0.2}
    assert resolved.provider_key == "openai"


@pytest.mark.asyncio
async def test_active_run_should_block_model_deletion() -> None:
    """运行未终止时应阻止删除其绑定的模型配置，避免暂停恢复发生配置缺失。"""

    class FakeSession:
        async def scalar(self, statement: object) -> str:
            _ = statement
            return "run-active"

    service = object.__new__(AiChatConfigService)
    service.session = FakeSession()  # type: ignore[assignment]

    with pytest.raises(AppException) as exc_info:
        await service._ensure_model_not_used_by_active_run(9)

    assert exc_info.value.code == "AI_CHAT_MODEL_ACTIVE_RUN_IN_USE"
