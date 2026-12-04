"""文件功能：验证聊天协议单一注册表、推理控制交集与 Pydantic 模型分派解析。"""

from __future__ import annotations

import pytest

from app.ai.chat_model_types import ResolvedChatModel
from app.ai.model_budget import derive_model_run_budget
from app.ai.model_protocols import CHAT_PROTOCOL_REGISTRY, get_chat_protocol_spec
from app.ai.pydantic_model_resolver import PydanticLlmModelResolver
from app.ai.reasoning_controls import build_reasoning_choices
from app.ai.secret_cipher import LlmSecretCipher
from app.core.exceptions import AppException
from app.schemas.model_config import ReasoningPolicy


def _resolved_model(
    *,
    protocol_key: str = "openai_chat",
    provider_key: str = "openai",
    model_id: str = "gpt-5",
    base_url: str | None = "https://api.openai.com/v1",
    reasoning: ReasoningPolicy | None = None,
    capability: dict | None = None,
    output_limit: int = 64_000,
) -> ResolvedChatModel:
    """构造测试用不可变聊天模型运行上下文。"""

    cap = capability or {
        "context_tokens": 200_000,
        "input_tokens": 180_000,
        "output_tokens": output_limit,
        "supports_tool_call": True,
        "supports_image_input": True,
        "supports_reasoning": True,
        "reasoning_options": {"types": ["toggle", "effort"], "effort": ["low", "medium", "high"]},
    }
    return ResolvedChatModel(
        id=1,
        scope="personal",
        name="测试模型",
        status="active",
        provider_config_id=10,
        provider_config_name="测试连接",
        provider_key=provider_key,
        provider_name="TestProvider",
        provider_status="active",
        base_url=base_url,
        api_key_ciphertext=LlmSecretCipher().encrypt("sk-test-key"),
        model_id=model_id,
        protocol_key=protocol_key,
        catalog_version="v1",
        capability=cap,
        advanced_config={},
        budget=derive_model_run_budget(180_000, provider_output_limit=output_limit),
        reasoning=reasoning or ReasoningPolicy(),
    )


def test_chat_protocol_registry_covers_all_eight_implemented_protocols() -> None:
    """单一协议注册表必须完整覆盖 8 个受支持协议及其约束。"""

    assert set(CHAT_PROTOCOL_REGISTRY) == {
        "openai_chat",
        "openai_compatible_chat",
        "openrouter_chat",
        "google_chat",
        "alibaba_openai_compatible",
        "deepseek_openai_compatible",
        "xiaomi_openai_compatible",
        "ollama_openai_compatible",
    }
    assert get_chat_protocol_spec("xiaomi_openai_compatible").max_completion_tokens == 131_072
    assert get_chat_protocol_spec("alibaba_openai_compatible").disable_thinking_for_structured_vision is True
    assert get_chat_protocol_spec("anthropic") is None


def test_build_reasoning_choices_intersects_model_and_protocol_controls() -> None:
    """推理选项构造只返回模型声明与协议传输共同支持的控制模式。"""

    cap = {
        "supports_reasoning": True,
        "reasoning_options": {"types": ["toggle", "effort"], "effort": ["none", "low", "high"]},
    }
    openai_choices = build_reasoning_choices(cap, "openai_chat")
    assert openai_choices["modes"] == ["auto", "disabled", "effort"]
    assert openai_choices["effort_options"] == ["low", "high"]
    assert openai_choices["supports_explicit_disable"] is True

    compat_choices = build_reasoning_choices(
        {"supports_reasoning": True, "reasoning_options": {"types": ["toggle", "effort"], "effort": ["high", "max"]}},
        "openai_compatible_chat",
    )
    assert compat_choices["modes"] == ["auto", "effort"]
    assert compat_choices["effort_options"] == ["high", "max"]
    assert compat_choices["supports_explicit_disable"] is False


def test_resolver_dispatches_strictly_by_protocol_key_and_rejects_unknown() -> None:
    """模型解析严格依赖 protocol_key，未知协议或缺失必填 Base URL 必须显式报错。"""

    resolver = PydanticLlmModelResolver()
    for protocol_key, base_url, model_id in (
        ("openai_chat", "https://api.openai.com/v1", "gpt-5"),
        ("openai_compatible_chat", "https://compatible.example/v1", "gpt-5"),
        ("openrouter_chat", "https://openrouter.ai/api/v1", "openai/gpt-5"),
        ("google_chat", None, "gemini-2.5-flash"),
        ("alibaba_openai_compatible", "https://dashscope.aliyuncs.com/compatible-mode/v1", "qwen-plus"),
        ("deepseek_openai_compatible", "https://api.deepseek.com", "deepseek-chat"),
        ("xiaomi_openai_compatible", "https://api.xiaomimimo.com/v1", "mimo-v2"),
        ("ollama_openai_compatible", "http://localhost:11434/v1", "llama3.1"),
    ):
        model = resolver.resolve_model(
            _resolved_model(protocol_key=protocol_key, provider_key="any", base_url=base_url, model_id=model_id)
        )
        assert model is not None

    with pytest.raises(AppException) as missing_url:
        resolver.resolve_model(_resolved_model(protocol_key="openai_compatible_chat", base_url=None))
    assert missing_url.value.code == "AI_LLM_BASE_URL_REQUIRED"

    with pytest.raises(AppException) as unknown_protocol:
        resolver.resolve_model(_resolved_model(protocol_key="anthropic_messages"))
    assert unknown_protocol.value.code == "AI_LLM_PROVIDER_UNSUPPORTED"


def test_resolver_settings_apply_protocol_reasoning_and_xiaomi_cap() -> None:
    """运行参数应按协议映射推理控制并执行协议级输出上限。"""

    resolver = PydanticLlmModelResolver()
    dashscope_settings = resolver.resolve_model_settings(
        _resolved_model(
            protocol_key="alibaba_openai_compatible",
            reasoning=ReasoningPolicy(mode="budget_tokens", value=4096),
            capability={
                "supports_reasoning": True,
                "reasoning_options": {"types": ["toggle", "budget_tokens"], "budget_tokens": {"min": 1024, "max": 8192}},
            },
        )
    )
    assert dashscope_settings["extra_body"] == {"enable_thinking": True, "thinking_budget": 4096}
    assert dashscope_settings["max_tokens"] == 32_768

    google_settings = resolver.resolve_model_settings(
        _resolved_model(protocol_key="google_chat", reasoning=ReasoningPolicy(mode="effort", value="high"))
    )
    assert google_settings["google_thinking_config"] == {"thinking_level": "HIGH", "include_thoughts": True}

    deepseek_settings = resolver.resolve_model_settings(
        _resolved_model(protocol_key="deepseek_openai_compatible", reasoning=ReasoningPolicy(mode="effort", value="max"))
    )
    assert deepseek_settings["extra_body"] == {"thinking": {"type": "enabled"}}
    assert deepseek_settings["openai_reasoning_effort"] == "max"

    xiaomi_settings = resolver.resolve_model_settings(
        _resolved_model(protocol_key="xiaomi_openai_compatible", base_url="https://api.xiaomimimo.com/v1")
    )
    assert xiaomi_settings["max_tokens"] <= 131_072
    assert xiaomi_settings["max_tokens"] == 32_768
