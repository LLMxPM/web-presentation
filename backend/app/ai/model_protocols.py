"""文件功能：统一 Models.dev 协议映射、聊天协议注册表、端点路由规则、槽位定义与受管高级参数校验。"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from typing import Any, Literal
from urllib.parse import urlsplit

from app.core.exceptions import AppException

# Pydantic AI 2.78+ 统一 `thinking` 设置支持的通用强度档位。
UNIFIED_THINKING_EFFORTS: tuple[str, ...] = ("minimal", "low", "medium", "high", "xhigh", "max")

# 匹配未展开的地址模板占位符（例如 {resource}、${REGION}、<host>）。
_URL_TEMPLATE_PATTERN = re.compile(r"(\$\{[^}]+\}|\{[A-Za-z0-9_.-]+\}|<[A-Za-z0-9_.-]+>)")

# 官方默认 SDK 源站，用于在目录省略 api_url 时仍记录明确的凭证源站。
OFFICIAL_SDK_DEFAULT_ORIGINS: dict[str, str] = {
    "openai": "https://api.openai.com",
    "openrouter": "https://openrouter.ai",
    "google": "https://generativelanguage.googleapis.com",
    "deepseek": "https://api.deepseek.com",
    "anthropic": "https://api.anthropic.com",
}

# 用户/模型配置禁止覆盖的顶层高级参数（由平台协议、凭证、预算与运行时统一接管）。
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
    "max_completion_tokens",
    "thinking",
    "thinking_summary",
    "cache",
    "reasoning",
    "openai_reasoning_effort",
    "openai_reasoning_summary",
    "openai_store",
    "openai_prompt_cache_retention",
    "google_thinking_config",
    "google_cached_content",
    "anthropic_thinking",
    "anthropic_effort",
    "anthropic_cache_instructions",
    "anthropic_cache_tool_definitions",
    "anthropic_cache_messages",
    "openrouter_reasoning",
    "extra_body",
})

# 深层嵌套 JSON 中同样受保护的推理、缓存与预算字段（统一小写比对）。
MANAGED_ADVANCED_NESTED_KEYS = frozenset({
    "reasoning",
    "reasoning_effort",
    "openai_reasoning_effort",
    "openai_reasoning_summary",
    "openai_store",
    "openai_prompt_cache_retention",
    "openrouter_reasoning",
    "google_thinking_config",
    "google_cached_content",
    "anthropic_thinking",
    "anthropic_effort",
    "anthropic_cache_instructions",
    "anthropic_cache_tool_definitions",
    "anthropic_cache_messages",
    "enable_thinking",
    "thinking_budget",
    "think",
    "thinking",
    "thinking_summary",
    "cache",
    "store",
    "max_tokens",
    "max_completion_tokens",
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


@dataclass(slots=True, frozen=True)
class ChatProtocolSpec:
    """描述单个已实现聊天协议的推理控制、缓存与路径映射规则。"""

    protocol_key: str
    reasoning_controls: frozenset[str]
    requires_base_url: bool = False
    dashscope_enable_thinking_fallback: bool = False
    supports_default_prompt_cache: bool = False
    official_provider_keys: frozenset[str] = frozenset()
    catalog_base_url_strip_suffix: str | None = None
    legacy_only: bool = False


@dataclass(slots=True, frozen=True)
class ResolvedEndpoint:
    """描述连接与模型合并后的有效请求端点、源站与官方直连判定。"""

    base_url: str | None
    endpoint_origin: str | None
    is_official_direct: bool
    endpoint_source: Literal["fixed", "model_catalog", "provider_catalog", "sdk_default"]


CHAT_PROTOCOL_REGISTRY: dict[str, ChatProtocolSpec] = {
    "openai_responses": ChatProtocolSpec(
        protocol_key="openai_responses",
        reasoning_controls=frozenset({"effort"}),
        supports_default_prompt_cache=True,
        official_provider_keys=frozenset({"openai"}),
    ),
    "openai_chat": ChatProtocolSpec(
        protocol_key="openai_chat",
        reasoning_controls=frozenset({"toggle", "effort"}),
        official_provider_keys=frozenset({"openai"}),
        legacy_only=True,
    ),
    "openai_compatible_chat": ChatProtocolSpec(
        protocol_key="openai_compatible_chat",
        reasoning_controls=frozenset({"effort"}),
        requires_base_url=True,
    ),
    "openrouter_chat": ChatProtocolSpec(
        protocol_key="openrouter_chat",
        reasoning_controls=frozenset({"toggle", "effort"}),
        supports_default_prompt_cache=True,
        official_provider_keys=frozenset({"openrouter"}),
    ),
    "google_chat": ChatProtocolSpec(
        protocol_key="google_chat",
        reasoning_controls=frozenset({"effort"}),
        official_provider_keys=frozenset({"google"}),
        catalog_base_url_strip_suffix="/v1beta",
    ),
    "anthropic_messages": ChatProtocolSpec(
        protocol_key="anthropic_messages",
        reasoning_controls=frozenset({"effort", "toggle"}),
        supports_default_prompt_cache=True,
        official_provider_keys=frozenset({"anthropic"}),
        catalog_base_url_strip_suffix="/v1",
    ),
    "alibaba_openai_compatible": ChatProtocolSpec(
        protocol_key="alibaba_openai_compatible",
        reasoning_controls=frozenset({"toggle"}),
        dashscope_enable_thinking_fallback=True,
    ),
    "deepseek_openai_compatible": ChatProtocolSpec(
        protocol_key="deepseek_openai_compatible",
        reasoning_controls=frozenset({"toggle", "effort"}),
        official_provider_keys=frozenset({"deepseek"}),
    ),
    "xiaomi_openai_compatible": ChatProtocolSpec(
        protocol_key="xiaomi_openai_compatible",
        reasoning_controls=frozenset({"toggle"}),
        requires_base_url=True,
        legacy_only=True,
    ),
    "ollama_openai_compatible": ChatProtocolSpec(
        protocol_key="ollama_openai_compatible",
        reasoning_controls=frozenset(),
        requires_base_url=True,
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


def _find_nested_managed_keys(value: Any, managed_keys: frozenset[str], path: str = "") -> list[str]:
    """递归查找高级配置 JSON 中受平台接管的字段路径。"""

    conflicts: list[str] = []
    if isinstance(value, dict):
        for key, child in value.items():
            key_text = str(key)
            child_path = f"{path}.{key_text}" if path else key_text
            if key_text.lower() in managed_keys:
                conflicts.append(child_path)
            conflicts.extend(_find_nested_managed_keys(child, managed_keys, child_path))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            conflicts.extend(_find_nested_managed_keys(child, managed_keys, f"{path}[{index}]"))
    return sorted(set(conflicts))


def validate_advanced_config(value: dict[str, Any] | None) -> dict[str, Any]:
    """统一校验高级参数，禁止在保存、快照恢复或执行前覆盖平台受管字段。"""

    if value is None:
        return {}
    if not isinstance(value, dict):
        raise AppException(status_code=400, code="AI_CHAT_ADVANCED_INVALID", detail="高级配置必须是 JSON 对象。")
    lowered_protected = {item.lower() for item in PROTECTED_ADVANCED_CONFIG_KEYS}
    conflicts = sorted(str(key) for key in value if str(key).lower() in lowered_protected)
    if conflicts:
        raise AppException(
            status_code=400,
            code="AI_CHAT_ADVANCED_CONFLICT",
            detail=f"高级配置包含受管字段：{', '.join(conflicts)}。",
        )
    nested = _find_nested_managed_keys(value, MANAGED_ADVANCED_NESTED_KEYS)
    if nested:
        raise AppException(
            status_code=400,
            code="AI_CHAT_ADVANCED_CONFLICT",
            detail=f"高级配置包含受管字段：{', '.join(nested)}。",
        )
    return dict(value)


def contains_url_template_placeholder(url: str | None) -> bool:
    """检测 URL 中是否包含未展开的模板变量占位符。"""

    return bool(_URL_TEMPLATE_PATTERN.search(str(url or "")))


def extract_url_origin(url: str | None) -> str | None:
    """提取并规范化 http(s) URL 的 scheme://host[:port] 源站；非法或模板 URL 返回 None。"""

    text = str(url or "").strip()
    if not text or contains_url_template_placeholder(text):
        return None
    try:
        parsed = urlsplit(text)
    except ValueError:
        return None
    scheme = (parsed.scheme or "").lower()
    if scheme not in {"http", "https"} or not parsed.hostname:
        return None
    host = parsed.hostname.lower()
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"
    try:
        port = parsed.port
    except ValueError:
        return None
    if port is None or (scheme == "http" and port == 80) or (scheme == "https" and port == 443):
        return f"{scheme}://{host}"
    return f"{scheme}://{host}:{port}"


def adapt_catalog_base_url(raw_url: str, protocol_key: str) -> str:
    """仅对跟随模式下来自目录的端点做确定性协议后缀映射，绝不改写用户固定地址。"""

    cleaned = str(raw_url or "").strip().rstrip("/")
    spec = get_chat_protocol_spec(protocol_key)
    if spec is None or not spec.catalog_base_url_strip_suffix:
        return cleaned
    suffix = spec.catalog_base_url_strip_suffix.rstrip("/")
    if suffix and cleaned.lower().endswith(suffix.lower()):
        stripped = cleaned[: len(cleaned) - len(suffix)].rstrip("/")
        return stripped or cleaned
    return cleaned


def extract_model_catalog_api_url(model_source_json: dict[str, Any] | None) -> str | None:
    """从 Models.dev 模型快照中提取模型级 provider.api 端点（若存在）。"""

    if not isinstance(model_source_json, dict):
        return None
    raw_provider = model_source_json.get("provider")
    if not isinstance(raw_provider, dict):
        return None
    api_url = str(raw_provider.get("api") or "").strip()
    return api_url or None


def resolve_effective_endpoint(
    *,
    provider_key: str,
    protocol_key: str,
    endpoint_mode: str,
    fixed_base_url: str | None,
    provider_catalog_api_url: str | None,
    model_catalog_api_url: str | None = None,
    has_api_key: bool = False,
    credential_origin: str | None = None,
    enforce_origin_drift: bool = True,
) -> ResolvedEndpoint:
    """按固定地址 vs 跟随默认规则解析请求端点，并拒绝未展开模板或凭证源站漂移。"""

    spec = get_chat_protocol_spec(protocol_key)
    mode = str(endpoint_mode or "follow_default").strip() or "follow_default"

    if mode == "fixed":
        raw_fixed = str(fixed_base_url or "").strip()
        if not raw_fixed:
            raise AppException(
                status_code=400,
                code="AI_LLM_BASE_URL_REQUIRED",
                detail="使用固定地址模式时必须填写可访问的 Base URL。",
            )
        if contains_url_template_placeholder(raw_fixed):
            raise AppException(
                status_code=400,
                code="AI_LLM_BASE_URL_TEMPLATE_UNRESOLVED",
                detail="检测到未展开的地址模板，请改用固定地址并填写实际可访问的 Base URL。",
            )
        origin = extract_url_origin(raw_fixed)
        if origin is None:
            raise AppException(
                status_code=400,
                code="AI_LLM_BASE_URL_INVALID",
                detail="Base URL 必须是合法的 http 或 https 地址。",
            )
        official_origin = OFFICIAL_SDK_DEFAULT_ORIGINS.get(provider_key)
        return ResolvedEndpoint(
            base_url=raw_fixed,
            endpoint_origin=origin,
            is_official_direct=bool(
                spec
                and provider_key in spec.official_provider_keys
                and official_origin
                and origin == official_origin
            ),
            endpoint_source="fixed",
        )

    model_api = str(model_catalog_api_url or "").strip() or None
    provider_api = str(provider_catalog_api_url or "").strip() or None
    selected_raw: str | None = model_api or provider_api
    source: Literal["model_catalog", "provider_catalog", "sdk_default"] = (
        "model_catalog" if model_api else "provider_catalog" if provider_api else "sdk_default"
    )

    if selected_raw is not None:
        if contains_url_template_placeholder(selected_raw):
            raise AppException(
                status_code=400,
                code="AI_LLM_BASE_URL_TEMPLATE_UNRESOLVED",
                detail="当前供应商目录默认地址包含未展开模板，请切换为固定地址并填写实际可访问的 Base URL。",
            )
        adapted = adapt_catalog_base_url(selected_raw, protocol_key)
        origin = extract_url_origin(adapted)
        if origin is None:
            raise AppException(
                status_code=400,
                code="AI_LLM_BASE_URL_INVALID",
                detail="当前供应商目录默认地址不是合法的 http 或 https 地址。",
            )
        if enforce_origin_drift and has_api_key and credential_origin and origin != credential_origin:
            raise AppException(
                status_code=409,
                code="AI_LLM_CREDENTIAL_ORIGIN_DRIFT",
                detail="当前供应商目录默认请求源站已变更，为防止 API Key 发往新地址已阻止请求。请前往 AI 设置确认并重新保存连接或切换为固定地址。",
            )
        official_provider = bool(spec and provider_key in spec.official_provider_keys)
        provider_origin = extract_url_origin(provider_api) if provider_api else OFFICIAL_SDK_DEFAULT_ORIGINS.get(provider_key)
        is_official = official_provider and (not model_api or origin == provider_origin)
        return ResolvedEndpoint(
            base_url=adapted,
            endpoint_origin=origin,
            is_official_direct=is_official,
            endpoint_source=source,
        )

    # 目录未提供 URL：仅当官方供应商明确走 SDK 内置端点时放行。
    if spec is not None and provider_key in spec.official_provider_keys and not spec.requires_base_url:
        origin = OFFICIAL_SDK_DEFAULT_ORIGINS.get(provider_key)
        if enforce_origin_drift and has_api_key and credential_origin and origin and origin != credential_origin:
            raise AppException(
                status_code=409,
                code="AI_LLM_CREDENTIAL_ORIGIN_DRIFT",
                detail="当前供应商默认请求源站已与保存凭证时不一致，请前往 AI 设置确认并重新保存连接。",
            )
        return ResolvedEndpoint(
            base_url=None,
            endpoint_origin=origin,
            is_official_direct=True,
            endpoint_source="sdk_default",
        )

    raise AppException(
        status_code=400,
        code="AI_LLM_BASE_URL_REQUIRED",
        detail="当前供应商目录未提供可用的默认接口地址，请切换为固定地址并填写 Base URL。",
    )


PROVIDER_PROTOCOL_OVERRIDES = {
    "openai": "openai_responses",
    "openrouter": "openrouter_chat",
    "google": "google_chat",
    "google-vertex": "google_chat",
    "anthropic": "anthropic_messages",
    "alibaba": "alibaba_openai_compatible",
    "alibaba-cn": "alibaba_openai_compatible",
    "deepseek": "deepseek_openai_compatible",
    "ollama": "ollama_openai_compatible",
    "ollama-cloud": "ollama_openai_compatible",
}

SUPPORTED_NPM_PROTOCOLS = {
    "@ai-sdk/openai": "openai_responses",
    "@ai-sdk/openai-compatible": "openai_compatible_chat",
    "@ai-sdk/google": "google_chat",
    "@openrouter/ai-sdk-provider": "openrouter_chat",
    "@ai-sdk/anthropic": "anthropic_messages",
}

# 模型级覆盖只映射到平台已原生接入的协议，避免误回退到供应商默认协议。
SUPPORTED_MODEL_NPM_PROTOCOLS = {
    "@ai-sdk/openai": "openai_responses",
    "@ai-sdk/openai-compatible": "openai_compatible_chat",
    "@ai-sdk/google": "google_chat",
    "@openrouter/ai-sdk-provider": "openrouter_chat",
    "@ai-sdk/anthropic": "anthropic_messages",
}

CATALOG_RULE_FINGERPRINT: str = hashlib.sha256(
    json.dumps(
        {
            "provider_overrides": sorted(PROVIDER_PROTOCOL_OVERRIDES.items()),
            "npm_protocols": sorted(SUPPORTED_NPM_PROTOCOLS.items()),
            "model_npm_protocols": sorted(SUPPORTED_MODEL_NPM_PROTOCOLS.items()),
            "strip_suffixes": {
                key: spec.catalog_base_url_strip_suffix
                for key, spec in sorted(CHAT_PROTOCOL_REGISTRY.items())
                if spec.catalog_base_url_strip_suffix
            },
        },
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
).hexdigest()[:16]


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
    return SUPPORTED_MODEL_NPM_PROTOCOLS.get(normalized_model_npm)
