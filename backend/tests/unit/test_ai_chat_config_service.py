"""文件功能：验证聊天配置的推理选项、预算派生与不可变运行时策略校验。"""

from types import SimpleNamespace

import pytest

from app.core.exceptions import AppException
from app.schemas.model_config import ReasoningPolicy
from app.services.ai_chat_capability_resolver import (
    derive_chat_run_budget,
    validate_chat_reasoning_policy,
)
from app.services.ai_chat_runtime_service import AiChatRuntimeService


def _capability(**overrides: object) -> dict[str, object]:
    """构造满足预算约束的目录能力。"""

    value: dict[str, object] = {
        "context_tokens": 200_000,
        "input_tokens": 190_000,
        "output_tokens": 10_000,
        "supports_tool_call": True,
        "supports_image_input": True,
        "supports_reasoning": True,
        "reasoning_options": {"types": ["toggle", "effort"], "effort": ["none", "low", "high"]},
    }
    value.update(overrides)
    return value


def test_effort_must_be_published_by_catalog() -> None:
    """用户强度必须同时属于目录枚举和平台固定转换器。"""

    validate_chat_reasoning_policy("agent_coordinator", "openai_chat", _capability(), ReasoningPolicy(mode="effort", value="high"))
    with pytest.raises(AppException) as error:
        validate_chat_reasoning_policy("agent_coordinator", "openai_chat", _capability(), ReasoningPolicy(mode="effort", value="xhigh"))
    assert error.value.code == "AI_CHAT_REASONING_EFFORT_UNSUPPORTED"


def test_generic_compatible_provider_uses_models_dev_effort_only() -> None:
    """通用 OpenAI-compatible 仅开放 Models.dev 明确声明的标准 effort。"""

    validate_chat_reasoning_policy(
        "agent_coordinator",
        "openai_compatible_chat",
        _capability(reasoning_options={"types": ["effort"], "effort": ["high", "max"]}),
        ReasoningPolicy(mode="effort", value="max"),
    )
    with pytest.raises(AppException) as error:
        validate_chat_reasoning_policy(
            "agent_coordinator",
            "openai_compatible_chat",
            _capability(reasoning_options={"types": ["toggle"]}),
            ReasoningPolicy(mode="disabled"),
        )
    assert error.value.code == "AI_CHAT_REASONING_DISABLE_UNSUPPORTED"


def test_reasoning_controls_require_model_and_protocol_intersection() -> None:
    """关闭、强度和预算必须同时得到模型元数据与固定协议转换器支持。"""

    effort_only = _capability(reasoning_options={"types": ["effort"], "effort": ["low", "high"]})
    with pytest.raises(AppException) as disabled_error:
        validate_chat_reasoning_policy("agent_coordinator", "google_chat", effort_only, ReasoningPolicy(mode="disabled"))
    assert disabled_error.value.code == "AI_CHAT_REASONING_DISABLE_UNSUPPORTED"

    budget = _capability(reasoning_options={"types": ["budget_tokens"], "budget_tokens": {"min": 1024}})
    validate_chat_reasoning_policy("agent_coordinator", "alibaba_openai_compatible", budget, ReasoningPolicy(mode="budget_tokens", value=2048))
    with pytest.raises(AppException) as budget_error:
        validate_chat_reasoning_policy("agent_coordinator", "openai_chat", budget, ReasoningPolicy(mode="budget_tokens", value=2048))
    assert budget_error.value.code == "AI_CHAT_REASONING_BUDGET_UNSUPPORTED"

    with pytest.raises(AppException) as range_error:
        validate_chat_reasoning_policy("agent_coordinator", "alibaba_openai_compatible", budget, ReasoningPolicy(mode="budget_tokens", value=512))
    assert range_error.value.code == "AI_CHAT_REASONING_BUDGET_INVALID"


def test_run_policy_uses_model_input_and_platform_output_cap() -> None:
    """Run 输入直接采用模型参数，输出统一封顶 32K，且策略返回新不可变对象。"""

    from app.ai.chat_model_types import ResolvedChatModel

    capability = _capability(
        context_tokens=300_000,
        input_tokens=240_000,
        output_tokens=60_000,
        reasoning_options={"types": ["effort"], "effort": ["low", "medium", "high"]},
        source="models.dev",
        verified=True,
    )
    budget = derive_chat_run_budget(capability, "openai_chat")
    resolved = ResolvedChatModel(
        id=1,
        scope="personal",
        name="推理模型",
        status="active",
        provider_config_id=2,
        provider_config_name="OpenAI",
        provider_key="openai",
        provider_name="OpenAI",
        provider_status="active",
        base_url="https://api.openai.com/v1",
        api_key_ciphertext=None,
        model_id="reasoning-model",
        protocol_key="openai_chat",
        catalog_version="v1",
        capability=capability,
        advanced_config={},
        budget=budget,
    )
    service = AiChatRuntimeService.__new__(AiChatRuntimeService)
    updated = service.apply_reasoning_policy(
        resolved,
        slot="agent_coordinator",
        reasoning=ReasoningPolicy(mode="effort", value="medium"),
    )
    snapshot = service.build_run_llm_snapshot(updated, selection_kind="explicit_config")

    assert resolved.reasoning.mode == "auto"
    assert updated.reasoning == ReasoningPolicy(mode="effort", value="medium")
    assert snapshot["reasoning_mode"] == "enabled"
    assert snapshot["reasoning_level"] == "medium"
    assert snapshot["usage_policy_json"] == {"reasoning": {"mode": "effort", "value": "medium"}}
    assert updated.budget.context_input_budget_tokens == 240_000
    assert updated.budget.max_output_tokens == 32_768
