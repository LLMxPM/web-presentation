"""文件功能：规范化 Models.dev 推理控制元数据，并计算统一 thinking 与协议交集能力。"""

from __future__ import annotations

from typing import Any

from app.ai.model_protocols import CHAT_PROTOCOL_REGISTRY, UNIFIED_THINKING_EFFORTS

REASONING_CONTROL_TYPES = {"toggle", "effort"}
_SUPPORTED_EFFORTS = frozenset(UNIFIED_THINKING_EFFORTS)

# 直接由聊天协议单一注册表派生，避免出现两份协议控制能力表。
PROTOCOL_REASONING_CONTROLS: dict[str, frozenset[str]] = {
    key: spec.reasoning_controls for key, spec in CHAT_PROTOCOL_REGISTRY.items()
}


def normalize_reasoning_options(value: Any) -> dict[str, Any]:
    """把 Models.dev 当前选项对象数组与旧格式统一为内部推理选项（不再开放手填 budget_tokens）。"""

    controls: list[dict[str, Any]] = []
    if isinstance(value, dict) and isinstance(value.get("type"), str):
        controls = [value]
    elif isinstance(value, (list, tuple)):
        if all(isinstance(item, str) for item in value):
            controls = [{"type": "effort", "values": list(value)}]
        else:
            controls = [item for item in value if isinstance(item, dict)]
    elif isinstance(value, dict):
        nested = value.get("options")
        if isinstance(nested, (list, tuple)) and any(isinstance(item, dict) for item in nested):
            controls = [item for item in nested if isinstance(item, dict)]
        else:
            effort = value.get("effort") or value.get("efforts") or value.get("levels") or nested
            if isinstance(effort, dict):
                effort = list(effort)
            if isinstance(effort, (list, tuple)):
                controls.append({"type": "effort", "values": list(effort)})
            for control_type in value.get("types", []) if isinstance(value.get("types"), list) else []:
                if control_type == "toggle":
                    controls.append({"type": "toggle"})

    types: list[str] = []
    efforts: list[str] = []
    for control in controls:
        control_type = str(control.get("type") or "").strip()
        if control_type not in REASONING_CONTROL_TYPES:
            continue
        if control_type not in types:
            types.append(control_type)
        if control_type == "effort":
            values = control.get("values")
            if isinstance(values, (list, tuple)):
                for item in values:
                    normalized = str(item).strip() if isinstance(item, str) else ""
                    if normalized and normalized not in efforts:
                        efforts.append(normalized)

    result: dict[str, Any] = {"types": types}
    if efforts:
        result["effort"] = efforts
    return result


def reasoning_control_types(value: Any) -> frozenset[str]:
    """返回模型目录明确声明的推理控制类型（toggle/effort）。"""

    return frozenset(normalize_reasoning_options(value).get("types", []))


def reasoning_effort_options(value: Any) -> list[str]:
    """返回模型声明与 SDK 统一 `thinking` 共同支持的强度枚举（保留 none 以便显式关闭识别）。"""

    options = normalize_reasoning_options(value).get("effort", [])
    allowed = _SUPPORTED_EFFORTS | {"none"}
    return [item for item in options if isinstance(item, str) and item in allowed]


def protocol_reasoning_controls(protocol_key: str) -> frozenset[str]:
    """返回当前协议已验证并支持的控制类型集合。"""

    return PROTOCOL_REASONING_CONTROLS.get(protocol_key, frozenset())


def supports_explicit_disable(options: Any, protocol_key: str) -> bool:
    """仅当模型声明与协议共同支持显式关闭推理时返回 True。"""

    model_controls = reasoning_control_types(options)
    protocol_controls = protocol_reasoning_controls(protocol_key)
    return bool(
        "toggle" in model_controls.intersection(protocol_controls)
        or ("effort" in protocol_controls and "none" in reasoning_effort_options(options))
    )


def build_reasoning_choices(capability: dict[str, Any], protocol_key: str) -> dict[str, Any]:
    """构造前端与 API 直接展示的推理可用选项，不含已废弃的 budget_tokens。"""

    supported = bool(capability.get("supports_reasoning"))
    options = capability.get("reasoning_options")
    modes: list[str] = ["auto"]
    effort_options: list[str] = []
    explicit_disable = False

    if supported:
        model_controls = reasoning_control_types(options)
        protocol_controls = protocol_reasoning_controls(protocol_key)
        explicit_disable = supports_explicit_disable(options, protocol_key)
        if explicit_disable:
            modes.append("disabled")
        raw_efforts = [item for item in reasoning_effort_options(options) if item != "none"]
        if "effort" in model_controls.intersection(protocol_controls) and raw_efforts:
            modes.append("effort")
            effort_options = raw_efforts

    return {
        "supported": supported,
        "modes": modes,
        "effort_options": effort_options,
        "budget_min": None,
        "budget_max": None,
        "supports_explicit_disable": explicit_disable,
    }
