"""文件功能：把不可变聊天模型运行上下文解析为 Pydantic AI 原生模型对象与统一 ModelSettings。"""

from __future__ import annotations

from typing import Any, Literal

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
from app.ai.llm_http_trace import build_llm_http_trace_client
from app.ai.model_protocols import (
    UNIFIED_THINKING_EFFORTS,
    ChatProtocolSpec,
    contains_url_template_placeholder,
    get_chat_protocol_spec,
    validate_advanced_config,
)
from app.ai.secret_cipher import LlmSecretCipher
from app.core.exceptions import AppException
from app.models.enums import RecordStatus

ModelCallPurpose = Literal["chat", "history_compression", "image_understanding"]
_VALID_EFFORT_SET = frozenset(UNIFIED_THINKING_EFFORTS)


class PydanticLlmModelResolver:
    """把不可变聊天模型上下文翻译为 Pydantic AI 原生模型对象与统一运行参数。"""

    def __init__(self) -> None:
        """初始化密钥解密器。"""

        self._cipher = LlmSecretCipher()

    def resolve_model(self, config: ResolvedChatModel) -> Any:
        """严格按模型级 protocol_key 构造 Pydantic AI 原生 model。"""

        if config.status != RecordStatus.ACTIVE.value:
            raise AppException(status_code=409, code="AI_LLM_CONFIG_DISABLED", detail="当前大模型配置不可用。")
        if config.provider_status != RecordStatus.ACTIVE.value:
            raise AppException(
                status_code=409,
                code="AI_LLM_PROVIDER_CONFIG_DISABLED",
                detail="当前大模型供应商配置不可用。",
            )

        # E2E mock 仍遵守模型与供应商启用状态；仅跳过真实协议对象的创建和凭证解析。
        from app.ai.testing.dispatch import resolve_mock_chat_model

        mock_model = resolve_mock_chat_model(config)
        if mock_model is not None:
            return mock_model

        model_id = str(config.model_id or "").strip()
        if not model_id:
            raise AppException(status_code=400, code="AI_LLM_MODEL_ID_REQUIRED", detail="当前大模型配置缺少模型 ID。")

        protocol_key = str(config.protocol_key or "").strip()
        protocol_spec = get_chat_protocol_spec(protocol_key)
        if protocol_spec is None:
            raise AppException(status_code=400, code="AI_LLM_PROVIDER_UNSUPPORTED", detail="当前模型协议暂不支持 Pydantic AI。")

        api_key = self._cipher.decrypt(config.api_key_ciphertext)
        base_url = str(config.base_url or "").strip() or None
        if base_url and contains_url_template_placeholder(base_url):
            raise AppException(
                status_code=400,
                code="AI_LLM_BASE_URL_TEMPLATE_UNRESOLVED",
                detail="检测到未展开的地址模板，请改用固定地址并填写实际可访问的 Base URL。",
            )
        if protocol_spec.requires_base_url and not base_url:
            raise AppException(
                status_code=400,
                code="AI_LLM_BASE_URL_REQUIRED",
                detail="当前协议连接必须配置 Base URL。",
            )

        http_client = build_llm_http_trace_client(config)
        provider_key = str(config.provider_key or protocol_key).strip() or protocol_key
        use_official_openai = bool(
            config.is_official_direct or (provider_key == "openai" and config.endpoint_mode != "fixed")
        )

        if protocol_key == "openai_responses":
            if not use_official_openai and not base_url:
                raise AppException(
                    status_code=400,
                    code="AI_LLM_BASE_URL_REQUIRED",
                    detail="第三方 Responses 网关连接必须配置 Base URL。",
                )
            responses_provider: Any = (
                OpenAIProvider(api_key=api_key or None, base_url=base_url, http_client=http_client)
                if use_official_openai
                else OpenAICompatibleProvider(
                    name=provider_key,
                    base_url=base_url,
                    api_key=api_key or None,
                    http_client=http_client,
                )
            )
            return OpenAIResponsesModel(model_id, provider=responses_provider)
        if protocol_key == "google_chat":
            return GoogleModel(
                model_id,
                provider=GoogleProvider(api_key=api_key or None, base_url=base_url, http_client=http_client),
            )
        if protocol_key == "anthropic_messages":
            return AnthropicModel(
                model_id,
                provider=AnthropicProvider(api_key=api_key or None, base_url=base_url, http_client=http_client),
            )
        if protocol_key == "openrouter_chat":
            return OpenRouterModel(
                model_id,
                provider=OpenRouterProvider(api_key=api_key or None, base_url=base_url, http_client=http_client),
            )
        if protocol_key == "ollama_openai_compatible":
            assert base_url is not None
            return OllamaModel(
                model_id,
                provider=OllamaProvider(base_url=base_url, api_key=api_key or None, http_client=http_client),
            )
        if protocol_key == "alibaba_openai_compatible":
            return OpenAIChatModel(
                model_id,
                provider=AlibabaProvider(api_key=api_key or None, base_url=base_url, http_client=http_client),
            )
        if protocol_key == "deepseek_openai_compatible":
            return DeepSeekChatModel(
                model_id,
                provider=DeepSeekProvider(api_key=api_key or None, base_url=base_url, http_client=http_client),
            )
        if protocol_key == "openai_chat":
            provider: Any = (
                OpenAIProvider(api_key=api_key or None, base_url=base_url, http_client=http_client)
                if provider_key == "openai"
                else OpenAICompatibleProvider(
                    name=provider_key,
                    base_url=base_url,
                    api_key=api_key or None,
                    http_client=http_client,
                )
            )
            return OpenAIChatModel(model_id, provider=provider)
        if protocol_key in {"openai_compatible_chat", "xiaomi_openai_compatible"}:
            return OpenAIChatModel(
                model_id,
                provider=OpenAICompatibleProvider(
                    name=provider_key,
                    base_url=base_url,
                    api_key=api_key or None,
                    http_client=http_client,
                ),
            )
        raise AppException(status_code=400, code="AI_LLM_PROVIDER_UNSUPPORTED", detail="当前模型协议暂不支持 Pydantic AI。")

    def resolve_model_settings(
        self,
        config: ResolvedChatModel,
        *,
        purpose: ModelCallPurpose = "chat",
        max_tokens_override: int | None = None,
    ) -> dict[str, Any]:
        """按调用用途统一装配 Pydantic AI ModelSettings（thinking/cache/store/max_tokens）。"""

        settings = validate_advanced_config(config.advanced_config)
        max_tokens = max(1, int(config.budget.max_output_tokens))
        if isinstance(max_tokens_override, int) and max_tokens_override > 0:
            max_tokens = min(max_tokens, max_tokens_override)
        settings["max_tokens"] = max_tokens

        protocol_spec = get_chat_protocol_spec(config.protocol_key)
        if protocol_spec is not None and protocol_spec.protocol_key == "openai_responses":
            # 平台自持本地消息历史与签名状态，禁止在 OpenAI Responses 服务端存储会话状态。
            settings["openai_store"] = False

        if purpose == "image_understanding":
            settings.setdefault("temperature", 0.1)

        if protocol_spec is not None:
            if purpose == "chat":
                self._apply_chat_reasoning_and_cache(config, protocol_spec, settings)
            else:
                self._apply_lightweight_purpose_reasoning(config, protocol_spec, settings)
        return settings

    @staticmethod
    def _apply_chat_reasoning_and_cache(
        config: ResolvedChatModel,
        protocol_spec: ChatProtocolSpec,
        settings: dict[str, Any],
    ) -> None:
        """为主对话用途写入统一 `thinking` 策略与官方直连默认提示词缓存。"""

        reasoning = config.reasoning
        supports_reasoning = bool(config.capability.get("supports_reasoning", False))
        controls = protocol_spec.reasoning_controls

        if reasoning.mode == "disabled":
            if protocol_spec.dashscope_enable_thinking_fallback:
                settings["extra_body"] = {"enable_thinking": False}
            elif "toggle" in controls or "effort" in controls:
                settings["thinking"] = False
        elif reasoning.mode == "effort" and supports_reasoning and reasoning.value:
            effort = str(reasoning.value).strip()
            if (
                not protocol_spec.dashscope_enable_thinking_fallback
                and "effort" in controls
                and effort in _VALID_EFFORT_SET
            ):
                settings["thinking"] = effort

        if protocol_spec.supports_default_prompt_cache and config.is_official_direct:
            settings["cache"] = True

    @staticmethod
    def _apply_lightweight_purpose_reasoning(
        config: ResolvedChatModel,
        protocol_spec: ChatProtocolSpec,
        settings: dict[str, Any],
    ) -> None:
        """为历史压缩和图片理解应用固定轻量推理策略（不沿用会话高强度推理，不启用缓存）。"""

        supports_reasoning = bool(config.capability.get("supports_reasoning", False))
        controls = protocol_spec.reasoning_controls

        if protocol_spec.dashscope_enable_thinking_fallback:
            settings["extra_body"] = {"enable_thinking": False}
            return
        if not supports_reasoning:
            return
        if "effort" in controls or "toggle" in controls:
            settings["thinking"] = False
