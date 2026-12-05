"""文件功能：定义聊天模型、图片模型、Key 复用及槽位绑定的接口 Schema。"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.models.enums import AiLlmConfigScope
from app.schemas.common import SchemaBase


class ReasoningPolicy(BaseModel):
    """单次聊天 Run 的推理策略。"""

    mode: Literal["auto", "disabled", "effort", "budget_tokens"] = "auto"
    value: str | int | None = None

    @model_validator(mode="after")
    def validate_value(self) -> "ReasoningPolicy":
        """约束需要值的模式，自动和关闭模式不携带值。"""

        if self.mode in {"auto", "disabled"} and self.value is not None:
            raise ValueError("auto/disabled 推理策略不能包含 value。")
        if self.mode == "effort" and not isinstance(self.value, str):
            raise ValueError("effort 推理策略必须提供字符串 value。")
        if self.mode == "budget_tokens" and (not isinstance(self.value, int) or self.value <= 0):
            raise ValueError("budget_tokens 推理策略必须提供正整数 value。")
        return self


class ApiKeyCopySource(BaseModel):
    """指定需要复用密钥的同范围已有供应商连接。"""

    domain: Literal["chat", "image"]
    provider_config_id: int = Field(ge=1)


def _reject_key_and_copy_together(api_key: str | None, copy_source: ApiKeyCopySource | None) -> None:
    """禁止同时提交明文 API Key 与跨连接复制源，确保输入语义单一。"""

    if copy_source is not None and str(api_key or "").strip():
        raise ValueError("不能同时填写 API Key 和 copy_api_key_from。")


ChatProviderEndpointMode = Literal["follow_default", "fixed"]


class ChatProviderConfigCreate(BaseModel):
    """创建聊天供应商连接，必须基于 Models.dev 目录供应商。"""

    name: str = Field(min_length=1, max_length=128)
    scope: AiLlmConfigScope = AiLlmConfigScope.PERSONAL
    catalog_provider_key: str = Field(min_length=1, max_length=128)
    endpoint_mode: ChatProviderEndpointMode | None = None
    base_url: str | None = Field(default=None, max_length=1024)
    api_key: str | None = Field(default=None, max_length=4096)
    copy_api_key_from: ApiKeyCopySource | None = None

    @model_validator(mode="after")
    def validate_key_source(self) -> "ChatProviderConfigCreate":
        """校验凭证输入与复用源互斥。"""

        _reject_key_and_copy_together(self.api_key, self.copy_api_key_from)
        return self


class ChatProviderConfigUpdate(BaseModel):
    """更新聊天供应商连接；供应商身份和协议不可修改。"""

    name: str | None = Field(default=None, min_length=1, max_length=128)
    endpoint_mode: ChatProviderEndpointMode | None = None
    base_url: str | None = Field(default=None, max_length=1024)
    api_key: str | None = Field(default=None, max_length=4096)
    copy_api_key_from: ApiKeyCopySource | None = None
    status: Literal["active", "archived"] | None = None

    @model_validator(mode="after")
    def validate_key_source(self) -> "ChatProviderConfigUpdate":
        """校验更新时新密钥与复用源互斥。"""

        _reject_key_and_copy_together(self.api_key, self.copy_api_key_from)
        return self


class ChatProviderConfigItem(SchemaBase):
    """聊天供应商连接响应。"""

    id: int
    scope: str
    editable: bool
    name: str
    provider_key: str
    provider_name: str
    protocol_key: str
    endpoint_mode: ChatProviderEndpointMode = "follow_default"
    base_url: str | None = None
    default_base_url: str | None = None
    has_api_key: bool
    api_key_masked: str | None = None
    status: str
    created_at: str | None = None
    updated_at: str | None = None


class EffectiveBudgetItem(SchemaBase):
    """服务端计算并下发的聊天模型运行预算，前端不再重复计算。"""

    budget_policy_version: str
    context_tokens: int
    input_tokens: int
    output_tokens: int
    request_output_tokens: int
    required_model_context_tokens: int
    compression_trigger_tokens: int
    compression_target_tokens: int


class ReasoningChoicesItem(SchemaBase):
    """模型能力与协议能力交集派生的可选推理控制。"""

    supported: bool
    modes: list[str]
    effort_options: list[str]
    budget_min: int | None = None
    budget_max: int | None = None
    supports_explicit_disable: bool = False


class ChatModelConfigCreate(BaseModel):
    """创建聊天模型配置。"""

    name: str = Field(min_length=1, max_length=128)
    scope: AiLlmConfigScope = AiLlmConfigScope.PERSONAL
    provider_config_id: int = Field(ge=1)
    model_id: str = Field(min_length=1, max_length=255)
    capability_override: dict[str, Any] = Field(default_factory=dict)
    advanced_config: dict[str, Any] = Field(default_factory=dict)


class ChatModelConfigUpdate(BaseModel):
    """更新聊天模型配置。"""

    name: str | None = Field(default=None, min_length=1, max_length=128)
    provider_config_id: int | None = Field(default=None, ge=1)
    model_id: str | None = Field(default=None, min_length=1, max_length=255)
    capability_override: dict[str, Any] | None = None
    advanced_config: dict[str, Any] | None = None
    status: Literal["active", "archived"] | None = None


class ChatModelConfigItem(SchemaBase):
    """聊天模型及合并后能力、预算与推理选项。"""

    id: int
    scope: str
    editable: bool
    name: str
    provider_config_id: int
    provider_name: str
    provider_key: str
    protocol_key: str
    model_id: str
    catalog_version: str | None = None
    capability: dict[str, Any]
    capability_override: dict[str, Any]
    advanced_config: dict[str, Any]
    effective_budget: EffectiveBudgetItem
    reasoning_choices: ReasoningChoicesItem
    status: str
    created_at: str | None = None
    updated_at: str | None = None


class ChatBindingUpdate(BaseModel):
    """更新聊天槽位模型；运行策略在发起会话时选择。"""

    model_config = ConfigDict(extra="forbid")

    model_config_id: int | None = Field(default=None, ge=1)
    scope: AiLlmConfigScope = AiLlmConfigScope.PERSONAL


class ChatBindingItem(SchemaBase):
    """聊天槽位绑定状态。"""

    slot: str
    slot_label: str = ""
    model_config_id: int | None = None
    model_name: str | None = None
    provider_config_id: int | None = None
    provider_config_name: str | None = None
    provider_key: str | None = None
    provider_name: str | None = None
    model_id: str | None = None
    supports_image_input: bool = False
    binding_ready: bool
    unavailable_reason: str | None = None
    inherited_from_global: bool = False


class ImageProviderCatalogItem(SchemaBase):
    """代码注册的图片供应商和模型。"""

    provider_key: str
    name: str
    docs_url: str
    default_base_url: str | None = None
    requires_base_url: bool
    models: list[dict[str, Any]]


class ImageProviderConfigCreate(BaseModel):
    """创建图片供应商连接。"""

    name: str = Field(min_length=1, max_length=128)
    scope: AiLlmConfigScope = AiLlmConfigScope.PERSONAL
    provider_key: str = Field(min_length=1, max_length=64)
    base_url: str | None = Field(default=None, max_length=1024)
    api_key: str | None = Field(default=None, max_length=4096)
    copy_api_key_from: ApiKeyCopySource | None = None

    @model_validator(mode="after")
    def validate_key_source(self) -> "ImageProviderConfigCreate":
        """校验凭证输入与复用源互斥。"""

        _reject_key_and_copy_together(self.api_key, self.copy_api_key_from)
        return self


class ImageProviderConfigUpdate(BaseModel):
    """更新图片供应商连接。"""

    name: str | None = Field(default=None, min_length=1, max_length=128)
    base_url: str | None = Field(default=None, max_length=1024)
    api_key: str | None = Field(default=None, max_length=4096)
    copy_api_key_from: ApiKeyCopySource | None = None
    status: Literal["active", "archived"] | None = None

    @model_validator(mode="after")
    def validate_key_source(self) -> "ImageProviderConfigUpdate":
        """校验更新时新密钥与复用源互斥。"""

        _reject_key_and_copy_together(self.api_key, self.copy_api_key_from)
        return self


class ImageProviderConfigItem(SchemaBase):
    """图片供应商连接响应。"""

    id: int
    scope: str
    editable: bool
    name: str
    provider_key: str
    provider_name: str
    base_url: str | None = None
    has_api_key: bool
    api_key_masked: str | None = None
    status: str
    created_at: str | None = None
    updated_at: str | None = None


class ImageModelConfigCreate(BaseModel):
    """创建图片模型配置。"""

    name: str = Field(min_length=1, max_length=128)
    scope: AiLlmConfigScope = AiLlmConfigScope.PERSONAL
    provider_config_id: int = Field(ge=1)
    model_id: str = Field(min_length=1, max_length=255)
    advanced_config: dict[str, Any] = Field(default_factory=dict)


class ImageModelConfigUpdate(BaseModel):
    """更新图片模型配置。"""

    name: str | None = Field(default=None, min_length=1, max_length=128)
    provider_config_id: int | None = Field(default=None, ge=1)
    model_id: str | None = Field(default=None, min_length=1, max_length=255)
    advanced_config: dict[str, Any] | None = None
    status: Literal["active", "archived"] | None = None


class ImageModelConfigItem(SchemaBase):
    """图片模型配置响应。"""

    id: int
    scope: str
    editable: bool
    name: str
    provider_config_id: int
    provider_name: str
    provider_key: str
    model_id: str
    capability: dict[str, Any]
    advanced_config: dict[str, Any]
    status: str
    created_at: str | None = None
    updated_at: str | None = None


class ImageBindingUpdate(BaseModel):
    """更新图片生成槽位。"""

    model_config_id: int | None = Field(default=None, ge=1)
    scope: AiLlmConfigScope = AiLlmConfigScope.PERSONAL


class ImageBindingItem(SchemaBase):
    """图片生成槽位绑定状态。"""

    slot: str = "image_generation"
    slot_label: str = "图片生成"
    model_config_id: int | None = None
    model_name: str | None = None
    provider_config_id: int | None = None
    provider_config_name: str | None = None
    provider_key: str | None = None
    provider_name: str | None = None
    model_id: str | None = None
    binding_ready: bool
    unavailable_reason: str | None = None
    inherited_from_global: bool = False
