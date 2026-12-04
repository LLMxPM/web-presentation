"""文件功能：集中处理聊天模型的能力合并、协议解析、预算派生、推理校验与槽位就绪判定。"""

from __future__ import annotations

from typing import Any

from app.ai.model_budget import ModelRunBudget, derive_model_run_budget
from app.ai.model_protocols import (
    get_chat_protocol_spec,
    get_chat_slot_spec,
    resolve_model_catalog_protocol,
)
from app.ai.reasoning_controls import (
    build_reasoning_choices,
    protocol_reasoning_controls,
    reasoning_budget_limits,
    reasoning_control_types,
    reasoning_effort_options,
    supports_explicit_disable,
)
from app.core.exceptions import AppException
from app.models.ai_chat_model import AiChatModelConfig, AiChatProviderConfig
from app.models.ai_model_catalog import AiChatModelCatalog, AiChatProviderCatalog
from app.models.enums import RecordStatus
from app.schemas.model_config import EffectiveBudgetItem, ReasoningChoicesItem, ReasoningPolicy

DEFAULT_CONTEXT_TOKENS = 200_000
DEFAULT_OUTPUT_TOKENS = 8_192

ALLOWED_CAPABILITY_OVERRIDE_KEYS = frozenset({
    "context_tokens",
    "input_tokens",
    "output_tokens",
    "input_modalities",
    "output_modalities",
    "supports_image_input",
    "supports_tool_call",
    "supports_structured_output",
    "supports_attachment",
    "supports_reasoning",
    "reasoning_options",
})


def merge_chat_capability(
    model_catalog: AiChatModelCatalog | None,
    override: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], str | None]:
    """按用户覆盖、Models.dev 当前目录、保守默认的优先级合并聊天模型能力。"""

    output_tokens = int(model_catalog.output_tokens or DEFAULT_OUTPUT_TOKENS) if model_catalog else DEFAULT_OUTPUT_TOKENS
    context_tokens = int(model_catalog.context_tokens or DEFAULT_CONTEXT_TOKENS) if model_catalog else DEFAULT_CONTEXT_TOKENS
    input_tokens = (
        int(model_catalog.input_tokens or max(1, context_tokens - output_tokens))
        if model_catalog
        else context_tokens - output_tokens
    )
    capability: dict[str, Any] = {
        "context_tokens": context_tokens,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "input_modalities": list(model_catalog.input_modalities_json or []) if model_catalog else ["text"],
        "output_modalities": list(model_catalog.output_modalities_json or []) if model_catalog else ["text"],
        "supports_image_input": bool(model_catalog and "image" in (model_catalog.input_modalities_json or [])),
        "supports_tool_call": bool(model_catalog.supports_tool_call) if model_catalog else False,
        "supports_structured_output": bool(model_catalog.supports_structured_output) if model_catalog else False,
        "supports_attachment": bool(model_catalog.supports_attachment) if model_catalog else False,
        "supports_reasoning": bool(model_catalog.supports_reasoning) if model_catalog else False,
        "reasoning_options": dict(model_catalog.reasoning_options_json or {}) if model_catalog else {},
        "source": "models.dev" if model_catalog else "conservative_default",
        "verified": bool(model_catalog),
        "is_current": bool(model_catalog and model_catalog.is_current),
    }

    clean_override = dict(override or {})
    unknown = sorted(set(clean_override) - ALLOWED_CAPABILITY_OVERRIDE_KEYS)
    if unknown:
        raise AppException(
            status_code=400,
            code="AI_CHAT_CAPABILITY_OVERRIDE_INVALID",
            detail=f"未知能力覆盖字段：{', '.join(unknown)}。",
        )
    capability.update(clean_override)
    for key in ("context_tokens", "input_tokens", "output_tokens"):
        value = capability.get(key)
        if not isinstance(value, int) or isinstance(value, bool) or value <= 0:
            raise AppException(status_code=400, code="AI_CHAT_CAPABILITY_LIMIT_INVALID", detail=f"{key} 必须是正整数。")
    if capability["input_tokens"] + capability["output_tokens"] > capability["context_tokens"]:
        raise AppException(
            status_code=400,
            code="AI_CHAT_CAPABILITY_LIMIT_INVALID",
            detail="输入与输出上限之和不能超过 context。",
        )
    return capability, model_catalog.catalog_version if model_catalog else None


def resolve_catalog_model_protocol(
    provider: AiChatProviderConfig,
    provider_catalog: AiChatProviderCatalog | None,
    model_catalog: AiChatModelCatalog | None,
    model_id: str,
    *,
    reject_unsupported: bool = False,
) -> tuple[str | None, bool]:
    """解析模型最终协议；返回 (protocol_key, is_supported)。目录明确声明未实现协议时返回不支持。"""

    if model_catalog is not None and model_catalog.protocol_key:
        raw_provider = (model_catalog.source_json or {}).get("provider")
        model_protocol = resolve_model_catalog_protocol(
            provider.provider_key,
            provider_catalog.npm_package if provider_catalog else None,
            raw_provider.get("npm") if isinstance(raw_provider, dict) else None,
        )
        if model_protocol is not None and get_chat_protocol_spec(model_protocol) is not None:
            return model_protocol, True
        if reject_unsupported:
            raise AppException(
                status_code=409,
                code="AI_CHAT_MODEL_PROTOCOL_UNSUPPORTED",
                detail="当前模型的目录协议尚未由平台实现。",
            )
        return None, False

    raw_models = (provider_catalog.source_json or {}).get("models", {}) if provider_catalog else {}
    raw_model = raw_models.get(model_id) if isinstance(raw_models, dict) else None
    if isinstance(raw_model, dict):
        raw_provider = raw_model.get("provider") if isinstance(raw_model.get("provider"), dict) else {}
        model_protocol = resolve_model_catalog_protocol(
            provider.provider_key,
            provider_catalog.npm_package if provider_catalog else None,
            raw_provider.get("npm"),
        )
        if model_protocol is None or get_chat_protocol_spec(model_protocol) is None:
            if reject_unsupported:
                raise AppException(
                    status_code=409,
                    code="AI_CHAT_MODEL_PROTOCOL_UNSUPPORTED",
                    detail="当前模型的目录协议尚未由平台实现。",
                )
            return None, False
        return model_protocol, True

    fallback_protocol = str(provider.protocol_key or "").strip()
    if get_chat_protocol_spec(fallback_protocol) is None:
        if reject_unsupported:
            raise AppException(
                status_code=409,
                code="AI_CHAT_MODEL_PROTOCOL_UNSUPPORTED",
                detail="当前供应商协议尚未由平台实现。",
            )
        return None, False
    return fallback_protocol, True


def derive_chat_run_budget(capability: dict[str, Any], protocol_key: str) -> ModelRunBudget:
    """按合并后的输入上限、输出上限和协议硬上限计算固定运行预算。"""

    input_tokens = int(capability.get("input_tokens") or DEFAULT_CONTEXT_TOKENS)
    output_limit = int(capability.get("output_tokens") or DEFAULT_OUTPUT_TOKENS)
    protocol_spec = get_chat_protocol_spec(protocol_key)
    if protocol_spec is not None and protocol_spec.max_completion_tokens is not None:
        output_limit = min(output_limit, protocol_spec.max_completion_tokens)
    return derive_model_run_budget(input_tokens, provider_output_limit=output_limit)


def build_effective_budget_item(capability: dict[str, Any], protocol_key: str) -> EffectiveBudgetItem:
    """构造下发给前端展示的服务端预算对象。"""

    budget = derive_chat_run_budget(capability, protocol_key)
    return EffectiveBudgetItem(
        budget_policy_version=budget.budget_policy_version,
        context_tokens=int(capability.get("context_tokens") or DEFAULT_CONTEXT_TOKENS),
        input_tokens=budget.context_window_tokens,
        output_tokens=int(capability.get("output_tokens") or DEFAULT_OUTPUT_TOKENS),
        request_output_tokens=budget.max_output_tokens,
        required_model_context_tokens=budget.required_model_context_tokens,
        compression_trigger_tokens=budget.compression_trigger_tokens,
        compression_target_tokens=budget.compression_target_tokens,
    )


def build_reasoning_choices_item(capability: dict[str, Any], protocol_key: str) -> ReasoningChoicesItem:
    """构造下发给前端的推理可选控制。"""

    choices = build_reasoning_choices(capability, protocol_key)
    return ReasoningChoicesItem(
        supported=bool(choices["supported"]),
        modes=list(choices["modes"]),
        effort_options=list(choices["effort_options"]),
        budget_min=choices["budget_min"],
        budget_max=choices["budget_max"],
        supports_explicit_disable=bool(choices["supports_explicit_disable"]),
    )


def validate_chat_slot_capability(slot: str, capability: dict[str, Any]) -> None:
    """按统一槽位定义校验模型客观能力是否满足要求。"""

    spec = get_chat_slot_spec(slot)
    if spec.requires_tool_call and not bool(capability.get("supports_tool_call")):
        raise AppException(
            status_code=409,
            code="AI_CHAT_TOOL_CALL_REQUIRED",
            detail="内容助手只能绑定明确支持 tool call 的模型。",
        )
    if spec.requires_image_input and not bool(capability.get("supports_image_input")):
        raise AppException(
            status_code=409,
            code="AI_CHAT_IMAGE_INPUT_REQUIRED",
            detail="图片理解槽位必须绑定支持图片输入的模型。",
        )


def evaluate_chat_slot_readiness(
    slot: str,
    model: AiChatModelConfig | None,
    provider_catalog: AiChatProviderCatalog | None,
    model_catalog: AiChatModelCatalog | None,
) -> tuple[bool, str | None, bool]:
    """统一评估绑定模型在指定槽位上的运行时就绪状态与不可用原因。"""

    spec = get_chat_slot_spec(slot)
    if model is None:
        return False, f"尚未绑定{spec.label}模型。", False
    provider = model.provider_config
    if model.status != RecordStatus.ACTIVE.value:
        return False, "当前绑定的聊天模型已停用。", False
    if provider is None or provider.status != RecordStatus.ACTIVE.value:
        return False, "当前绑定的聊天供应商连接已停用。", False

    protocol_key, protocol_supported = resolve_catalog_model_protocol(
        provider,
        provider_catalog,
        model_catalog,
        model.model_id,
        reject_unsupported=False,
    )
    if not protocol_supported or not protocol_key:
        return False, "当前模型的目录协议尚未由平台支持。", False

    capability, _ = merge_chat_capability(model_catalog, model.capability_override_json or {})
    supports_image_input = bool(capability.get("supports_image_input", False))
    try:
        validate_chat_slot_capability(slot, capability)
    except AppException as exc:
        return False, exc.detail, supports_image_input
    return True, None, supports_image_input


def validate_chat_reasoning_policy(
    slot: str,
    protocol_key: str,
    capability: dict[str, Any],
    reasoning: ReasoningPolicy,
) -> None:
    """验证单次 Run 推理策略是否符合槽位能力及模型与协议的交集。"""

    validate_chat_slot_capability(slot, capability)
    if reasoning.mode != "auto" and not bool(capability.get("supports_reasoning")):
        raise AppException(status_code=400, code="AI_CHAT_REASONING_UNSUPPORTED", detail="当前模型不支持显式推理策略。")

    model_controls = reasoning_control_types(capability.get("reasoning_options"))
    protocol_controls = protocol_reasoning_controls(protocol_key)
    if reasoning.mode != "auto" and not protocol_controls:
        raise AppException(
            status_code=400,
            code="AI_CHAT_REASONING_TRANSPORT_UNKNOWN",
            detail="当前协议连接仅支持自动推理策略。",
        )
    if reasoning.mode == "disabled" and not supports_explicit_disable(capability.get("reasoning_options"), protocol_key):
        raise AppException(
            status_code=400,
            code="AI_CHAT_REASONING_DISABLE_UNSUPPORTED",
            detail="模型与协议不能共同保证关闭推理。",
        )
    if reasoning.mode == "effort":
        options = reasoning_effort_options(capability.get("reasoning_options"))
        if "effort" not in model_controls.intersection(protocol_controls) or str(reasoning.value) not in options:
            raise AppException(
                status_code=400,
                code="AI_CHAT_REASONING_EFFORT_UNSUPPORTED",
                detail="推理强度不在当前目录模型公布的可用选项中。",
            )
    if reasoning.mode == "budget_tokens":
        if "budget_tokens" not in model_controls.intersection(protocol_controls):
            raise AppException(
                status_code=400,
                code="AI_CHAT_REASONING_BUDGET_UNSUPPORTED",
                detail="当前协议不支持推理 token 预算。",
            )
        limits = reasoning_budget_limits(capability.get("reasoning_options"))
        value = int(reasoning.value or 0)
        if value < limits.get("min", 1) or (limits.get("max") is not None and value > limits["max"]):
            raise AppException(
                status_code=400,
                code="AI_CHAT_REASONING_BUDGET_INVALID",
                detail="推理 token 预算超出当前模型公布的范围。",
            )
