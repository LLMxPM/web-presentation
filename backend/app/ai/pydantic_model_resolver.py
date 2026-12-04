"""文件功能：把不可变聊天模型运行上下文解析为 Pydantic AI 可执行模型对象与设置。"""

from __future__ import annotations

from typing import Any

from pydantic_ai.models.openai import OpenAIChatModel
from pydantic_ai.models.openrouter import OpenRouterModel
from pydantic_ai.providers.alibaba import AlibabaProvider
from pydantic_ai.providers.deepseek import DeepSeekProvider
from pydantic_ai.providers.google import GoogleProvider
from pydantic_ai.providers.ollama import OllamaProvider
from pydantic_ai.providers.openai import OpenAIProvider
from pydantic_ai.providers.openrouter import OpenRouterProvider

from app.ai.chat_model_types import ResolvedChatModel
from app.ai.google_model_compat import GoogleCompatibleModel
from app.ai.llm_http_trace import build_llm_http_trace_client
from app.ai.model_protocols import (
    DASHSCOPE_THINKING_BUDGET_DEFAULT,
    ChatProtocolSpec,
    get_chat_protocol_spec,
)
from app.ai.secret_cipher import LlmSecretCipher
from app.core.exceptions import AppException
from app.models.enums import RecordStatus


class PydanticLlmModelResolver:
    """把不可变聊天模型上下文翻译为 Pydantic AI 模型对象与运行参数。"""

    def __init__(self) -> None:
        """初始化密钥解密器。"""

        self._cipher = LlmSecretCipher()

    def resolve_model(self, config: ResolvedChatModel) -> Any:
        """严格按模型级 protocol_key 构造 Pydantic AI model。"""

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
        if protocol_spec.requires_base_url and not base_url:
            raise AppException(
                status_code=400,
                code="AI_LLM_BASE_URL_REQUIRED",
                detail="OpenAI-compatible 聊天供应商必须配置 Base URL。",
            )

        http_client = build_llm_http_trace_client(config)

        if protocol_key == "google_chat":
            return GoogleCompatibleModel(
                model_id,
                provider=GoogleProvider(api_key=api_key or None, base_url=base_url, http_client=http_client),
            )
        if protocol_key == "openrouter_chat":
            return OpenRouterModel(
                model_id,
                provider=OpenRouterProvider(api_key=api_key or None, http_client=http_client),
            )
        if protocol_key == "ollama_openai_compatible":
            return OpenAIChatModel(
                model_id,
                provider=OllamaProvider(
                    base_url=base_url or "http://localhost:11434/v1",
                    api_key=api_key or None,
                    http_client=http_client,
                ),
            )
        if protocol_key == "alibaba_openai_compatible":
            return OpenAIChatModel(
                model_id,
                provider=AlibabaProvider(api_key=api_key or None, base_url=base_url, http_client=http_client),
            )
        if protocol_key == "deepseek_openai_compatible":
            return OpenAIChatModel(
                model_id,
                provider=DeepSeekProvider(api_key=api_key or None, http_client=http_client),
            )
        if protocol_key in {"openai_chat", "openai_compatible_chat", "xiaomi_openai_compatible"}:
            return OpenAIChatModel(
                model_id,
                provider=OpenAIProvider(api_key=api_key or None, base_url=base_url, http_client=http_client),
            )
        raise AppException(status_code=400, code="AI_LLM_PROVIDER_UNSUPPORTED", detail="当前模型协议暂不支持 Pydantic AI。")

    def resolve_model_settings(self, config: ResolvedChatModel) -> dict[str, Any]:
        """把不可变运行上下文翻译为 Pydantic AI model_settings。"""

        settings: dict[str, Any] = dict(config.advanced_config or {})
        protocol_spec = get_chat_protocol_spec(config.protocol_key)
        max_tokens = int(config.budget.max_output_tokens)
        if protocol_spec is not None and protocol_spec.max_completion_tokens is not None:
            max_tokens = min(max_tokens, protocol_spec.max_completion_tokens)
        settings["max_tokens"] = max_tokens
        if protocol_spec is not None:
            self._apply_thinking_settings(config, protocol_spec, settings)
        return settings

    def _apply_thinking_settings(
        self,
        config: ResolvedChatModel,
        protocol_spec: ChatProtocolSpec,
        settings: dict[str, Any],
    ) -> None:
        """按协议注册表声明的运输方式写入推理控制参数。"""

        reasoning = config.reasoning
        if reasoning.mode == "auto":
            return
        enabled = reasoning.mode in {"effort", "budget_tokens"}
        if enabled and not bool(config.capability.get("supports_reasoning", False)):
            return

        transport = protocol_spec.reasoning_transport
        if transport == "openai_reasoning":
            effort_val = str(reasoning.value) if reasoning.mode == "effort" and reasoning.value else "none"
            settings.setdefault("openai_reasoning_effort", effort_val)
            return
        if transport == "openrouter_reasoning":
            effort_val = str(reasoning.value) if reasoning.mode == "effort" and reasoning.value else "none"
            settings.setdefault("openrouter_reasoning", {"effort": effort_val})
            return
        if transport == "google_thinking_level":
            if enabled and reasoning.mode == "effort" and reasoning.value:
                settings.setdefault(
                    "google_thinking_config",
                    {"thinking_level": str(reasoning.value).upper(), "include_thoughts": True},
                )
            return
        if transport == "ollama_think":
            think_val: Any = str(reasoning.value) if reasoning.mode == "effort" and reasoning.value else False
            self._merge_extra_body(settings, {"think": think_val})
            return
        if transport == "dashscope_enable_thinking":
            body: dict[str, Any] = {"enable_thinking": enabled}
            if enabled:
                budget_val = (
                    int(reasoning.value)
                    if reasoning.mode == "budget_tokens" and reasoning.value is not None
                    else DASHSCOPE_THINKING_BUDGET_DEFAULT
                )
                body["thinking_budget"] = budget_val
            self._merge_extra_body(settings, body)
            return
        if transport == "openai_extra_body_thinking":
            self._merge_extra_body(settings, {"thinking": {"type": "enabled" if enabled else "disabled"}})
            if (
                enabled
                and protocol_spec.protocol_key == "deepseek_openai_compatible"
                and reasoning.mode == "effort"
                and reasoning.value
            ):
                settings.setdefault("openai_reasoning_effort", str(reasoning.value))

    @staticmethod
    def _merge_extra_body(settings: dict[str, Any], patch: dict[str, Any]) -> None:
        """把平台派生的 extra_body 合并进高级配置，避免覆盖用户自定义字段。"""

        current = settings.get("extra_body")
        if isinstance(current, dict):
            merged = {**current, **patch}
        else:
            merged = dict(patch)
        settings["extra_body"] = merged
