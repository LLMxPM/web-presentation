"""文件功能：统一 Models.dev 协议映射、聊天协议注册表、槽位定义与受管高级参数键。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from app.core.exceptions import AppException

MIMO_MAX_COMPLETION_TOKENS = 131_072
DASHSCOPE_THINKING_BUDGET_DEFAULT = 5_000

PROTECTED_ADVANCED_CONFIG_KEYS = frozenset({
    "id",
    "name",
    "provider",
    "api_key",
    "base_url",
    "client",
    "async_client",
    "http_client",
    "host",
    "max_tokens",
    "reasoning",
    "openai_reasoning_effort",
    "openrouter_reasoning",
    "google_thinking_config",
})

MANAGED_ADVANCED_NESTED_KEYS = frozenset({
    "reasoning",
    "openai_reasoning_effort",
    "openrouter_reasoning",
    "google_thinking_config",
    "enable_thinking",
    "thinking_budget",
    "think",
    "thinking",
    "max_tokens",
    "max_output_tokens",
    "request_max_output_tokens",
    "request_output_tokens",
    "model_max_output_tokens",
    "context_window_tokens",
    "runtime_headroom_tokens",
    "compression_trigger_tokens",
    "compression_target_tokens",
    "compression_target_ratio",
})

ReasoningTransport = Literal[
    "openai_reasoning",
    "openrouter_reasoning",
    "google_thinking_level",
    "dashscope_enable_thinking",
    "openai_extra_body_thinking",
    "ollama_think",
]


@dataclass(slots=True, frozen=True)
class ChatProtocolSpec:
    """描述单个已实现聊天协议的推理控制、运输方式与硬限制。"""

    protocol_key: str
    reasoning_controls: frozenset[str]
    reasoning_transport: ReasoningTransport
    requires_base_url: bool = False
    max_completion_tokens: int | None = None
    disable_thinking_for_structured_vision: bool = False


CHAT_PROTOCOL_REGISTRY: dict[str, ChatProtocolSpec] = {
    "openai_chat": ChatProtocolSpec(
        protocol_key="openai_chat",
        reasoning_controls=frozenset({"toggle", "effort"}),
        reasoning_transport="openai_reasoning",
    ),
    "openai_compatible_chat": ChatProtocolSpec(
        protocol_key="openai_compatible_chat",
        reasoning_controls=frozenset({"effort"}),
        reasoning_transport="openai_reasoning",
        requires_base_url=True,
    ),
    "openrouter_chat": ChatProtocolSpec(
        protocol_key="openrouter_chat",
        reasoning_controls=frozenset({"toggle", "effort"}),
        reasoning_transport="openrouter_reasoning",
    ),
    "google_chat": ChatProtocolSpec(
        protocol_key="google_chat",
        reasoning_controls=frozenset({"effort"}),
        reasoning_transport="google_thinking_level",
    ),
    "alibaba_openai_compatible": ChatProtocolSpec(
        protocol_key="alibaba_openai_compatible",
        reasoning_controls=frozenset({"toggle", "budget_tokens"}),
        reasoning_transport="dashscope_enable_thinking",
        disable_thinking_for_structured_vision=True,
    ),
    "deepseek_openai_compatible": ChatProtocolSpec(
        protocol_key="deepseek_openai_compatible",
        reasoning_controls=frozenset({"toggle", "effort"}),
        reasoning_transport="openai_extra_body_thinking",
    ),
    "xiaomi_openai_compatible": ChatProtocolSpec(
        protocol_key="xiaomi_openai_compatible",
        reasoning_controls=frozenset({"toggle"}),
        reasoning_transport="openai_extra_body_thinking",
        requires_base_url=True,
        max_completion_tokens=MIMO_MAX_COMPLETION_TOKENS,
    ),
    "ollama_openai_compatible": ChatProtocolSpec(
        protocol_key="ollama_openai_compatible",
        reasoning_controls=frozenset({"toggle", "effort"}),
        reasoning_transport="ollama_think",
    ),
}


@dataclass(slots=True, frozen=True)
class ChatSlotSpec:
    """描述聊天能力槽位名称与硬能力要求。"""

    slot: str
    label: str
    requires_tool_call: bool = False
    requires_image_input: bool = False


CHAT_SLOT_DEFINITIONS: dict[str, ChatSlotSpec] = {
    "agent_coordinator": ChatSlotSpec(
        slot="agent_coordinator",
        label="内容助手",
        requires_tool_call=True,
    ),
    "image_understanding": ChatSlotSpec(
        slot="image_understanding",
        label="图片理解",
        requires_image_input=True,
    ),
}


def get_chat_protocol_spec(protocol_key: str) -> ChatProtocolSpec | None:
    """按 protocol_key 查询平台已实现的聊天协议定义。"""

    return CHAT_PROTOCOL_REGISTRY.get(str(protocol_key or "").strip())


def get_chat_slot_spec(slot: str) -> ChatSlotSpec:
    """校验并返回聊天槽位定义，未知槽位抛出业务异常。"""

    definition = CHAT_SLOT_DEFINITIONS.get(str(slot or "").strip())
    if definition is None:
        raise AppException(status_code=400, code="AI_CHAT_SLOT_UNSUPPORTED", detail="不支持的聊天模型槽位。")
    return definition


PROVIDER_PROTOCOL_OVERRIDES = {
    "openai": "openai_chat",
    "openrouter": "openrouter_chat",
    "google": "google_chat",
    "google-vertex": "google_chat",
    "alibaba": "alibaba_openai_compatible",
    "alibaba-cn": "alibaba_openai_compatible",
    "deepseek": "deepseek_openai_compatible",
    "xiaomi": "xiaomi_openai_compatible",
    "ollama-cloud": "ollama_openai_compatible",
}

SUPPORTED_NPM_PROTOCOLS = {
    "@ai-sdk/openai": "openai_chat",
    "@ai-sdk/openai-compatible": "openai_compatible_chat",
    "@ai-sdk/google": "google_chat",
    "@openrouter/ai-sdk-provider": "openrouter_chat",
}

# 模型级覆盖只能映射到当前已经接入的协议。
# @ai-sdk/openai 在 OpenCode 等混合供应商中通常对应 Responses API；该协议尚未
# 纳入当前运行时，因此不能沿用供应商默认的 OpenAI-compatible 协议，也不能入目录。
SUPPORTED_MODEL_NPM_PROTOCOLS = {
    "@ai-sdk/openai-compatible": "openai_compatible_chat",
    "@ai-sdk/google": "google_chat",
    "@openrouter/ai-sdk-provider": "openrouter_chat",
}


def resolve_catalog_protocol(provider_key: str, npm_package: str | None) -> str | None:
    """把供应商级 Models.dev npm 声明映射为平台已实现的协议。"""

    override = PROVIDER_PROTOCOL_OVERRIDES.get(provider_key)
    if override is not None:
        return override
    return SUPPORTED_NPM_PROTOCOLS.get(str(npm_package or "").strip())


def resolve_model_catalog_protocol(
    provider_key: str,
    provider_npm_package: str | None,
    model_npm_package: str | None = None,
) -> str | None:
    """解析模型最终协议；模型级 npm 覆盖优先，无法实现的协议返回 None。"""

    normalized_model_npm = str(model_npm_package or "").strip()
    if not normalized_model_npm:
        return resolve_catalog_protocol(provider_key, provider_npm_package)

    # OpenAI 自有供应商的同协议声明继续使用现有 Chat Completions 适配器；
    # 其它显式覆盖必须命中模型级白名单，不能错误回退到供应商默认协议。
    if provider_key == "openai" and normalized_model_npm == "@ai-sdk/openai":
        return "openai_chat"
    return SUPPORTED_MODEL_NPM_PROTOCOLS.get(normalized_model_npm)
