"""文件功能：验证新 run 模型覆盖、既有 run 快照冻结恢复及源站/连接漂移拦截。"""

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


class _FakeRuntimeSession:
    """模拟仅支持按主键读取目录供应商而不触发真实 SQL 查询的只读会话。"""

    def __init__(self, provider_catalog: object = None) -> None:
        self._provider_catalog = provider_catalog

    async def get(self, model_cls: object, key: object) -> object:
        _ = model_cls, key
        return self._provider_catalog


def _orm_model_row(
    *,
    config_id: int = 9,
    provider_id: int = 3,
    provider_key: str = "openai",
    endpoint_mode: str = "fixed",
    base_url: str | None = "https://api.openai.com/v1",
    credential_origin: str | None = "https://api.openai.com",
    api_key_ciphertext: str | None = "enc:rotated-key",
    advanced_config_json: dict | None = None,
) -> SimpleNamespace:
    """构造用于测试快照恢复校验的伪 ORM 行对象。"""

    provider = SimpleNamespace(
        id=provider_id,
        name="OpenAI 连接",
        provider_key=provider_key,
        protocol_key="openai_responses",
        endpoint_mode=endpoint_mode,
        base_url=base_url,
        credential_origin=credential_origin,
        api_key_ciphertext=api_key_ciphertext,
        status="active",
    )
    return SimpleNamespace(
        id=config_id,
        scope="personal",
        name="当前模型",
        status="active",
        model_id="edited-model",
        protocol_key="openai_responses",
        catalog_version="v2",
        advanced_config_json=advanced_config_json or {},
        provider_config=provider,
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
async def test_existing_run_should_restore_snapshot_parameters_and_allow_rotated_key() -> None:
    """暂停续跑应固定启动时端点、模型与预算，不受目录上下架影响并允许同源站轮换密钥。"""

    row = _orm_model_row(api_key_ciphertext="enc:rotated-secret")
    service = AiChatRuntimeService(_FakeRuntimeSession(), user_id=1)  # type: ignore[arg-type]

    async def fake_row(config_id: int) -> SimpleNamespace:
        assert config_id == 9
        return row

    service._get_selectable_model_row_or_raise = fake_row  # type: ignore[method-assign]

    facade = object.__new__(AgentSessionFacade)
    facade._chat_runtime_service = lambda: service  # type: ignore[method-assign]
    run_model = SimpleNamespace(
        run_id="run-1",
        session_id="session-1",
        agent_id="agent-coordinator",
        llm_config_id=9,
        llm_config_snapshot_json={
            "provider_config_id": 3,
            "provider_key": "openai",
            "model_id": "delisted-original-model",
            "protocol_key": "openai_responses",
            "endpoint_mode": "fixed",
            "endpoint_base_url": "https://api.openai.com/v1",
            "endpoint_origin": "https://api.openai.com",
            "is_official_direct": False,
            "max_output_tokens": 8_000,
            "advanced_config_json": {"temperature": 0.2},
        },
    )

    resolved = await facade.resolve_run_llm_config(
        run_model=run_model,
        slot="agent_coordinator",
    )

    assert resolved.model_id == "delisted-original-model"
    assert resolved.protocol_key == "openai_responses"
    assert resolved.base_url == "https://api.openai.com/v1"
    assert resolved.api_key_ciphertext == "enc:rotated-secret"
    assert resolved.request_output_tokens == 8_000
    assert resolved.advanced_config_json == {"temperature": 0.2}
    assert resolved.provider_key == "openai"


@pytest.mark.asyncio
async def test_existing_run_should_reject_rebound_connection_or_changed_origin() -> None:
    """快照恢复若发现模型改绑连接或固定地址/凭证源站漂移，必须显式拒绝恢复。"""

    service = AiChatRuntimeService(_FakeRuntimeSession(), user_id=1)  # type: ignore[arg-type]

    rebound_row = _orm_model_row(provider_id=99)

    async def fake_rebound(config_id: int) -> SimpleNamespace:
        _ = config_id
        return rebound_row

    service._get_selectable_model_row_or_raise = fake_rebound  # type: ignore[method-assign]
    with pytest.raises(AppException) as rebound_err:
        await service.restore_from_run_snapshot(
            9,
            {"provider_config_id": 3, "provider_key": "openai", "endpoint_origin": "https://api.openai.com"},
            slot="agent_coordinator",
        )
    assert rebound_err.value.code == "AI_LLM_RUN_SNAPSHOT_ENDPOINT_DRIFT"

    drifted_row = _orm_model_row(
        provider_id=3,
        endpoint_mode="fixed",
        base_url="https://other-gateway.example/v1",
        credential_origin="https://other-gateway.example",
    )

    async def fake_drifted(config_id: int) -> SimpleNamespace:
        _ = config_id
        return drifted_row

    service._get_selectable_model_row_or_raise = fake_drifted  # type: ignore[method-assign]
    with pytest.raises(AppException) as drift_err:
        await service.restore_from_run_snapshot(
            9,
            {"provider_config_id": 3, "provider_key": "openai", "endpoint_origin": "https://api.openai.com"},
            slot="agent_coordinator",
        )
    assert drift_err.value.code == "AI_LLM_RUN_SNAPSHOT_ENDPOINT_DRIFT"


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
