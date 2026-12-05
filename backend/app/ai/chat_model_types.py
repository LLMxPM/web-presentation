"""文件功能：定义不可变的聊天模型运行时解析值对象，隔离 ORM 与执行态。"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

from app.ai.model_budget import ModelRunBudget
from app.schemas.model_config import ReasoningPolicy


@dataclass(frozen=True, slots=True)
class ResolvedChatModel:
    """一次运行时或会话解析得到的只读聊天模型上下文。"""

    id: int
    scope: str
    name: str
    status: str
    provider_config_id: int
    provider_config_name: str
    provider_key: str
    provider_name: str
    provider_status: str
    base_url: str | None
    api_key_ciphertext: str | None
    model_id: str
    protocol_key: str
    catalog_version: str | None
    capability: dict[str, Any]
    advanced_config: dict[str, Any]
    budget: ModelRunBudget
    reasoning: ReasoningPolicy = field(default_factory=ReasoningPolicy)
    endpoint_mode: str = "follow_default"
    endpoint_origin: str | None = None
    is_official_direct: bool = False
    catalog_endpoint_source: Literal["fixed", "model_catalog", "provider_catalog", "sdk_default"] = "sdk_default"

    @property
    def supports_image_input(self) -> bool:
        """返回合并后能力声明是否支持图片输入。"""

        return bool(self.capability.get("supports_image_input", False))

    @property
    def context_window_tokens(self) -> int:
        """返回本轮运行可用的输入上下文预算。"""

        return self.budget.context_window_tokens

    @property
    def budget_policy_version(self) -> str:
        """返回当前预算策略版本号。"""

        return self.budget.budget_policy_version

    @property
    def request_output_tokens(self) -> int:
        """返回本轮请求允许的最大输出 token 数。"""

        return self.budget.max_output_tokens

    @property
    def runtime_headroom_tokens(self) -> int:
        """返回运行时预留空间。"""

        return self.budget.runtime_headroom_tokens

    @property
    def compression_trigger_tokens(self) -> int:
        """返回触发历史摘要压缩的输入阈值。"""

        return self.budget.compression_trigger_tokens

    @property
    def compression_target_tokens(self) -> int:
        """返回压缩摘要的目标 token 数。"""

        return self.budget.compression_target_tokens

    @property
    def advanced_config_json(self) -> dict[str, Any]:
        """兼容历史消费方读取高级参数字典。"""

        return dict(self.advanced_config)
