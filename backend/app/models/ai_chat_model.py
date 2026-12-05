"""文件功能：定义瘦身后的聊天模型供应商连接、模型配置与槽位绑定数据模型。"""

from __future__ import annotations

from sqlalchemy import ForeignKey, Integer, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.db.indexes import partial_index
from app.models.enums import AiLlmConfigScope, AiLlmSlot, RecordStatus
from app.models.mixins import AuditMixin, TimestampMixin


class AiChatProviderConfig(TimestampMixin, AuditMixin, Base):
    """用户或平台可复用的聊天模型供应商连接，必须关联 Models.dev 目录供应商。"""

    __tablename__ = "ai_chat_provider_configs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True, index=True)
    scope: Mapped[str] = mapped_column(String(32), nullable=False, default=AiLlmConfigScope.PERSONAL.value, index=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    provider_key: Mapped[str] = mapped_column(
        ForeignKey("ai_chat_provider_catalog.provider_key"), nullable=False, index=True
    )
    protocol_key: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    endpoint_mode: Mapped[str] = mapped_column(String(32), nullable=False, default="follow_default")
    base_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    credential_origin: Mapped[str | None] = mapped_column(String(255), nullable=True)
    api_key_ciphertext: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default=RecordStatus.ACTIVE.value, index=True)

    user = relationship("User", back_populates="chat_provider_configs")
    models: Mapped[list["AiChatModelConfig"]] = relationship(back_populates="provider_config")


class AiChatModelConfig(TimestampMixin, AuditMixin, Base):
    """聊天模型配置；能力与预算由服务端结合目录实时合并，不持久化派生冗余列。"""

    __tablename__ = "ai_chat_model_configs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True, index=True)
    scope: Mapped[str] = mapped_column(String(32), nullable=False, default=AiLlmConfigScope.PERSONAL.value, index=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    provider_config_id: Mapped[int] = mapped_column(
        ForeignKey("ai_chat_provider_configs.id"), nullable=False, index=True
    )
    model_id: Mapped[str] = mapped_column(String(255), nullable=False)
    protocol_key: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    advanced_config_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    capability_override_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    catalog_version: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default=RecordStatus.ACTIVE.value, index=True)

    user = relationship("User", back_populates="chat_model_configs")
    provider_config: Mapped[AiChatProviderConfig] = relationship(back_populates="models")
    slot_bindings: Mapped[list["AiChatSlotBinding"]] = relationship(back_populates="model_config")


class AiChatSlotBinding(TimestampMixin, AuditMixin, Base):
    """记录聊天能力槽位绑定；只保存模型指针，不保存运行策略。"""

    __tablename__ = "ai_chat_slot_bindings"
    __table_args__ = (
        partial_index(
            "uq_ai_chat_slot_bindings_personal_user_slot",
            ("user_id", "slot"),
            "scope = 'personal'",
            unique=True,
        ),
        partial_index(
            "uq_ai_chat_slot_bindings_global_slot",
            ("slot",),
            "scope = 'global'",
            unique=True,
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True, index=True)
    scope: Mapped[str] = mapped_column(String(32), nullable=False, default=AiLlmConfigScope.PERSONAL.value, index=True)
    slot: Mapped[str] = mapped_column(String(64), nullable=False, default=AiLlmSlot.AGENT_COORDINATOR.value)
    model_config_id: Mapped[int | None] = mapped_column(
        ForeignKey("ai_chat_model_configs.id"), nullable=True, index=True
    )

    user = relationship("User", back_populates="chat_slot_bindings")
    model_config: Mapped[AiChatModelConfig | None] = relationship(back_populates="slot_bindings")
