"""文件功能：验证聊天协议单一注册表、推理控制交集与 Pydantic 原生模型和统一 Settings 分派。"""

from __future__ import annotations

import pytest
from pydantic_ai.models.anthropic import AnthropicModel
from pydantic_ai.models.deepseek import DeepSeekChatModel
from pydantic_ai.models.google import GoogleModel
from pydantic_ai.models.ollama import OllamaModel
from pydantic_ai.models.openai import OpenAIChatModel, OpenAIResponsesModel
from pydantic_ai.models.openrouter import OpenRouterModel
from pydantic_ai.providers.alibaba import AlibabaProvider
from pydantic_ai.providers.anthropic import AnthropicProvider
from pydantic_ai.providers.deepseek import DeepSeekProvider
from pydantic_ai.providers.google import GoogleProvider
from pydantic_ai.providers.ollama import OllamaProvider
from pydantic_ai.providers.openai import OpenAIProvider
from pydantic_ai.providers.openai_compatible import OpenAICompatibleProvider
from pydantic_ai.providers.openrouter import OpenRouterProvider

from app.ai.chat_model_types import ResolvedChatModel
from app.ai.model_budget import derive_model_run_budget
from app.ai.model_protocols import CHAT_PROTOCOL_REGISTRY, get_chat_protocol_spec, validate_advanced_config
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
    advanced_config: dict | None = None,
    output_limit: int = 64_000,
    endpoint_mode: str = "follow_default",
    is_official_direct: bool = False,
) -> ResolvedChatModel:
    """构造测试用不可变聊天模型运行上下文。"""

    cap = capability or {
        "context_tokens": 200_000,
        "input_tokens": 180_000,
        "output_tokens": output_limit,
        "supports_tool_call": True,
        "supports_image_input": True,
        "supports_reasoning": True,
        "reasoning_options": {"types": ["toggle", "effort"], "effort": ["low", "medium", "high", "max"]},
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
        advanced_config=advanced_config or {},
        budget=derive_model_run_budget(180_000, provider_output_limit=output_limit),
        reasoning=reasoning or ReasoningPolicy(),
        endpoint_mode=endpoint_mode,
        is_official_direct=is_official_direct,
    )


def test_chat_protocol_registry_covers_all_implemented_protocols() -> None:
    """单一协议注册表必须完整覆盖当前 10 个受支持协议及其规则约束。"""

    assert set(CHAT_PROTOCOL_REGISTRY) == {
        "openai_responses",
        "openai_chat",
        "openai_compatible_chat",
        "openrouter_chat",
        "google_chat",
        "anthropic_messages",
        "alibaba_openai_compatible",
        "deepseek_openai_compatible",
        "xiaomi_openai_compatible",
        "ollama_openai_compatible",
    }
    assert get_chat_protocol_spec("openai_responses").supports_default_prompt_cache is True
    assert get_chat_protocol_spec("anthropic_messages").supports_default_prompt_cache is True
    assert get_chat_protocol_spec("openai_chat").legacy_only is True
    assert get_chat_protocol_spec("xiaomi_openai_compatible").legacy_only is True
    assert get_chat_protocol_spec("alibaba_openai_compatible").dashscope_enable_thinking_fallback is True
    assert get_chat_protocol_spec("ollama_openai_compatible").reasoning_controls == frozenset()
    assert get_chat_protocol_spec("bedrock") is None


def test_build_reasoning_choices_intersects_model_and_protocol_controls() -> None:
    """推理选项构造只返回模型声明与协议共同支持的控制模式，不再暴露 budget_tokens。"""

    cap = {
        "supports_reasoning": True,
        "reasoning_options": {"types": ["toggle", "effort", "budget_tokens"], "effort": ["none", "low", "high"]},
    }
    openai_choices = build_reasoning_choices(cap, "openai_chat")
    assert openai_choices["modes"] == ["auto", "disabled", "effort"]
    assert openai_choices["effort_options"] == ["low", "high"]
    assert openai_choices["budget_min"] is None
    assert openai_choices["budget_max"] is None
    assert openai_choices["supports_explicit_disable"] is True

    compat_choices = build_reasoning_choices(
        {"supports_reasoning": True, "reasoning_options": {"types": ["toggle", "effort"], "effort": ["high", "max"]}},
        "openai_compatible_chat",
    )
    assert compat_choices["modes"] == ["auto", "effort"]
    assert compat_choices["effort_options"] == ["high", "max"]
    assert compat_choices["supports_explicit_disable"] is False

    ollama_choices = build_reasoning_choices(cap, "ollama_openai_compatible")
    assert ollama_choices["modes"] == ["auto"]
    assert ollama_choices["effort_options"] == []
    assert ollama_choices["supports_explicit_disable"] is False


def test_resolver_dispatches_strictly_to_native_models_and_rejects_unknown() -> None:
    """模型解析严格依赖 protocol_key 并返回 Pydantic AI 原生 Model/Provider 实例。"""

    resolver = PydanticLlmModelResolver()
    cases = (
        ("openai_responses", "openai", None, "gpt-5", OpenAIResponsesModel, OpenAIProvider),
        ("openai_responses", "opencode", "https://opencode.ai/zen/v1", "gpt-5", OpenAIResponsesModel, OpenAICompatibleProvider),
        ("openai_chat", "openai", "https://api.openai.com/v1", "gpt-5", OpenAIChatModel, OpenAIProvider),
        (
            "openai_compatible_chat",
            "opencode",
            "https://compatible.example/v1",
            "gpt-5",
            OpenAIChatModel,
            OpenAICompatibleProvider,
        ),
        ("openrouter_chat", "openrouter", "https://openrouter.ai/api/v1", "openai/gpt-5", OpenRouterModel, OpenRouterProvider),
        ("google_chat", "google", None, "gemini-2.5-flash", GoogleModel, GoogleProvider),
        ("anthropic_messages", "anthropic", None, "claude-sonnet-4-6", AnthropicModel, AnthropicProvider),
        (
            "alibaba_openai_compatible",
            "alibaba-cn",
            "https://dashscope.aliyuncs.com/compatible-mode/v1",
            "qwen-plus",
            OpenAIChatModel,
            AlibabaProvider,
        ),
        ("deepseek_openai_compatible", "deepseek", "https://api.deepseek.com", "deepseek-chat", DeepSeekChatModel, DeepSeekProvider),
        (
            "xiaomi_openai_compatible",
            "xiaomi",
            "https://api.xiaomimimo.com/v1",
            "mimo-v2",
            OpenAIChatModel,
            OpenAICompatibleProvider,
        ),
        ("ollama_openai_compatible", "ollama", "http://localhost:11434/v1", "llama3.1", OllamaModel, OllamaProvider),
    )
    for protocol_key, provider_key, base_url, model_id, expected_cls, expected_provider_cls in cases:
        model = resolver.resolve_model(
            _resolved_model(protocol_key=protocol_key, provider_key=provider_key, base_url=base_url, model_id=model_id)
        )
        assert isinstance(model, expected_cls)
        assert isinstance(model.provider, expected_provider_cls)

    with pytest.raises(AppException) as missing_url:
        resolver.resolve_model(_resolved_model(protocol_key="openai_compatible_chat", base_url=None))
    assert missing_url.value.code == "AI_LLM_BASE_URL_REQUIRED"

    with pytest.raises(AppException) as missing_ollama_url:
        resolver.resolve_model(_resolved_model(protocol_key="ollama_openai_compatible", provider_key="ollama", base_url=None))
    assert missing_ollama_url.value.code == "AI_LLM_BASE_URL_REQUIRED"

    with pytest.raises(AppException) as unknown_protocol:
        resolver.resolve_model(_resolved_model(protocol_key="bedrock_converse"))
    assert unknown_protocol.value.code == "AI_LLM_PROVIDER_UNSUPPORTED"


def test_resolver_settings_use_unified_thinking_and_purpose_isolation() -> None:
    """主对话使用统一 thinking，历史压缩与图片理解固定低推理，DashScope 保留 enable_thinking 过渡例外。"""

    resolver = PydanticLlmModelResolver()

    google_chat = resolver.resolve_model_settings(
        _resolved_model(protocol_key="google_chat", reasoning=ReasoningPolicy(mode="effort", value="high"))
    )
    assert google_chat == {"max_tokens": 32_768, "thinking": "high"}

    deepseek_chat = resolver.resolve_model_settings(
        _resolved_model(protocol_key="deepseek_openai_compatible", reasoning=ReasoningPolicy(mode="effort", value="max"))
    )
    assert deepseek_chat == {"max_tokens": 32_768, "thinking": "max"}

    dashscope_disabled = resolver.resolve_model_settings(
        _resolved_model(
            protocol_key="alibaba_openai_compatible",
            provider_key="alibaba-cn",
            reasoning=ReasoningPolicy(mode="disabled"),
            capability={"supports_reasoning": True, "reasoning_options": {"types": ["toggle"]}},
        )
    )
    assert dashscope_disabled == {"max_tokens": 32_768, "extra_body": {"enable_thinking": False}}

    # 历史压缩与图片理解统一使用最低思考开销 thinking=False，并忽略会话级高强度推理选择。
    compression = resolver.resolve_model_settings(
        _resolved_model(protocol_key="deepseek_openai_compatible", reasoning=ReasoningPolicy(mode="effort", value="high")),
        purpose="history_compression",
        max_tokens_override=1_500,
    )
    assert compression == {"max_tokens": 1_500, "thinking": False}

    vision = resolver.resolve_model_settings(
        _resolved_model(protocol_key="google_chat", reasoning=ReasoningPolicy(mode="effort", value="high")),
        purpose="image_understanding",
    )
    assert vision == {"max_tokens": 32_768, "temperature": 0.1, "thinking": False}

    # 官方 OpenRouter 主对话直连默认开启提示词缓存；非官方、压缩和视觉不开启。
    openrouter_chat = resolver.resolve_model_settings(
        _resolved_model(
            protocol_key="openrouter_chat",
            provider_key="openrouter",
            reasoning=ReasoningPolicy(mode="auto"),
            is_official_direct=True,
        ),
        purpose="chat",
    )
    assert openrouter_chat == {"max_tokens": 32_768, "cache": True}

    openrouter_fixed = resolver.resolve_model_settings(
        _resolved_model(
            protocol_key="openrouter_chat",
            provider_key="openrouter",
            reasoning=ReasoningPolicy(mode="auto"),
            is_official_direct=False,
        ),
        purpose="chat",
    )
    assert openrouter_fixed == {"max_tokens": 32_768}

    openrouter_compression = resolver.resolve_model_settings(
        _resolved_model(
            protocol_key="openrouter_chat",
            provider_key="openrouter",
            is_official_direct=True,
        ),
        purpose="history_compression",
        max_tokens_override=1_000,
    )
    assert openrouter_compression == {"max_tokens": 1_000, "thinking": False}

    dashscope_vision = resolver.resolve_model_settings(
        _resolved_model(protocol_key="alibaba_openai_compatible", reasoning=ReasoningPolicy(mode="auto")),
        purpose="image_understanding",
    )
    assert dashscope_vision == {"max_tokens": 32_768, "temperature": 0.1, "extra_body": {"enable_thinking": False}}

    ollama_compression = resolver.resolve_model_settings(
        _resolved_model(protocol_key="ollama_openai_compatible", provider_key="ollama"),
        purpose="history_compression",
        max_tokens_override=1_200,
    )
    assert ollama_compression == {"max_tokens": 1_200}


def test_validate_advanced_config_blocks_managed_fields_and_extra_body() -> None:
    """受管字段校验应在顶层和嵌套层统一拒绝 extra_body、thinking、cache、store 与预算字段。"""

    assert validate_advanced_config({"temperature": 0.3, "top_p": 0.9}) == {"temperature": 0.3, "top_p": 0.9}

    for invalid in (
        {"extra_body": {"foo": "bar"}},
        {"thinking": "low"},
        {"cache": True},
        {"openai_store": True},
        {"max_completion_tokens": 1000},
        {"custom": {"enable_thinking": False}},
    ):
        with pytest.raises(AppException) as err:
            validate_advanced_config(invalid)
        assert err.value.code == "AI_CHAT_ADVANCED_CONFLICT"
