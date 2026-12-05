"""文件功能：管理聊天供应商连接、聊天模型与能力槽位绑定。"""

from __future__ import annotations

from typing import Any

from sqlalchemy import delete, or_, select, tuple_
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.ai.model_protocols import (
    adapt_catalog_base_url,
    contains_url_template_placeholder,
    get_chat_protocol_spec,
    get_chat_slot_spec,
    resolve_effective_endpoint,
    validate_advanced_config,
)
from app.ai.secret_cipher import LlmSecretCipher
from app.core.exceptions import AppException
from app.models.ai_agent_runtime import AiAgentRun
from app.models.ai_chat_model import AiChatModelConfig, AiChatProviderConfig, AiChatSlotBinding
from app.models.ai_model_catalog import AiChatModelCatalog, AiChatProviderCatalog
from app.models.enums import AiLlmConfigScope, RecordStatus, UserRole
from app.schemas.model_config import (
    ChatBindingItem,
    ChatBindingUpdate,
    ChatModelConfigCreate,
    ChatModelConfigItem,
    ChatModelConfigUpdate,
    ChatProviderConfigCreate,
    ChatProviderConfigItem,
    ChatProviderConfigUpdate,
)
from app.services.ai_api_key_copy import resolve_copied_api_key_ciphertext
from app.services.ai_chat_capability_resolver import (
    build_effective_budget_item,
    build_reasoning_choices_item,
    evaluate_chat_slot_readiness,
    merge_chat_capability,
    resolve_catalog_model_protocol,
    validate_chat_slot_capability,
)

ACTIVE_RUN_STATUSES = ("pending", "running", "paused", "waiting_external", "cancelling")


class AiChatConfigService:
    """聊天配置领域服务；供应商必须基于 Models.dev 目录，支持同范围安全复用密钥。"""

    def __init__(self, session: AsyncSession, *, user_id: int, user_role: str) -> None:
        self.session = session
        self.user_id = user_id
        self.user_role = user_role
        self.cipher = LlmSecretCipher()

    async def list_providers(self) -> list[ChatProviderConfigItem]:
        """列出个人和全局聊天供应商连接，并批量预加载目录信息以消除 N+1。"""

        rows = (
            await self.session.scalars(
                self._visible(AiChatProviderConfig).order_by(AiChatProviderConfig.updated_at.desc())
            )
        ).all()
        if not rows:
            return []
        provider_keys = sorted({row.provider_key for row in rows})
        catalogs = {
            item.provider_key: item
            for item in (
                await self.session.scalars(
                    select(AiChatProviderCatalog).where(AiChatProviderCatalog.provider_key.in_(provider_keys))
                )
            ).all()
        }
        return [self._provider_item(row, catalogs.get(row.provider_key)) for row in rows]

    async def create_provider(self, payload: ChatProviderConfigCreate, *, operator_id: int) -> ChatProviderConfigItem:
        """创建基于 Models.dev 目录的聊天供应商连接。"""

        self._require_scope_write(payload.scope)
        catalog = await self.session.get(AiChatProviderCatalog, payload.catalog_provider_key)
        if catalog is None:
            from app.services.ai_model_catalog_service import AiModelCatalogService

            await AiModelCatalogService(self.session).ensure_minimal_catalog()
            catalog = await self.session.get(AiChatProviderCatalog, payload.catalog_provider_key)
        if catalog is None or not catalog.is_current:
            raise AppException(status_code=400, code="AI_CHAT_PROVIDER_CATALOG_UNKNOWN", detail="目录中不存在当前供应商。")

        requested_base_url = self._text(payload.base_url)
        if payload.endpoint_mode is None:
            endpoint_mode = "fixed" if requested_base_url is not None else "follow_default"
        else:
            endpoint_mode = payload.endpoint_mode
            if endpoint_mode == "follow_default" and requested_base_url is not None:
                raise AppException(
                    status_code=400,
                    code="AI_LLM_ENDPOINT_MODE_CONFLICT",
                    detail="跟随目录默认地址模式不能同时填写自定义 Base URL。",
                )
            if endpoint_mode == "fixed" and requested_base_url is None:
                raise AppException(
                    status_code=400,
                    code="AI_LLM_BASE_URL_REQUIRED",
                    detail="使用固定地址模式时必须填写 Base URL。",
                )

        # 跟随模式下绝不把目录 default_base_url 写入连接表；仅保存真实手填的固定地址。
        stored_base_url = requested_base_url if endpoint_mode == "fixed" else None
        endpoint = resolve_effective_endpoint(
            provider_key=catalog.provider_key,
            protocol_key=catalog.protocol_key,
            endpoint_mode=endpoint_mode,
            fixed_base_url=stored_base_url,
            provider_catalog_api_url=catalog.api_url,
            has_api_key=False,
            enforce_origin_drift=False,
        )

        if payload.copy_api_key_from is not None:
            api_key_ciphertext: str | None = await resolve_copied_api_key_ciphertext(
                self.session,
                source=payload.copy_api_key_from,
                target_scope=payload.scope.value,
                user_id=self.user_id,
                user_role=self.user_role,
                cipher=self.cipher,
            )
        else:
            api_key_ciphertext = self.cipher.encrypt(self._text(payload.api_key))

        row = AiChatProviderConfig(
            user_id=None if payload.scope == AiLlmConfigScope.GLOBAL else self.user_id,
            scope=payload.scope.value,
            name=payload.name.strip(),
            provider_key=catalog.provider_key,
            protocol_key=catalog.protocol_key,
            endpoint_mode=endpoint_mode,
            base_url=stored_base_url,
            credential_origin=endpoint.endpoint_origin if api_key_ciphertext else None,
            api_key_ciphertext=api_key_ciphertext,
            status=RecordStatus.ACTIVE.value,
            created_by=operator_id,
            updated_by=operator_id,
        )
        self.session.add(row)
        await self.session.commit()
        await self.session.refresh(row)
        return self._provider_item(row, catalog)

    async def update_provider(
        self,
        row_id: int,
        payload: ChatProviderConfigUpdate,
        *,
        operator_id: int,
    ) -> ChatProviderConfigItem:
        """更新名称、凭证、地址模式与固定地址，并在主动保存时刷新凭证源站。"""

        row = await self._provider(row_id, editable=True)
        catalog = await self.session.get(AiChatProviderCatalog, row.provider_key)
        if payload.name is not None:
            row.name = payload.name.strip()

        has_mode_update = "endpoint_mode" in payload.model_fields_set and payload.endpoint_mode is not None
        has_base_url_update = "base_url" in payload.model_fields_set
        requested_base_url = self._text(payload.base_url) if has_base_url_update else None

        if has_mode_update:
            next_mode = str(payload.endpoint_mode)
            if next_mode == "follow_default" and has_base_url_update and requested_base_url is not None:
                raise AppException(
                    status_code=400,
                    code="AI_LLM_ENDPOINT_MODE_CONFLICT",
                    detail="跟随目录默认地址模式不能同时填写自定义 Base URL。",
                )
        elif has_base_url_update:
            next_mode = "fixed" if requested_base_url is not None else "follow_default"
        else:
            next_mode = row.endpoint_mode or "follow_default"

        if next_mode == "follow_default":
            next_base_url: str | None = None
        else:
            next_base_url = requested_base_url if has_base_url_update else self._text(row.base_url)
            if next_base_url is None:
                raise AppException(
                    status_code=400,
                    code="AI_LLM_BASE_URL_REQUIRED",
                    detail="使用固定地址模式时必须填写 Base URL。",
                )

        endpoint = resolve_effective_endpoint(
            provider_key=row.provider_key,
            protocol_key=row.protocol_key,
            endpoint_mode=next_mode,
            fixed_base_url=next_base_url,
            provider_catalog_api_url=catalog.api_url if catalog else None,
            has_api_key=False,
            enforce_origin_drift=False,
        )
        endpoint_changed = (next_mode != row.endpoint_mode) or (next_base_url != row.base_url)
        row.endpoint_mode = next_mode
        row.base_url = next_base_url

        key_updated = False
        if payload.copy_api_key_from is not None:
            row.api_key_ciphertext = await resolve_copied_api_key_ciphertext(
                self.session,
                source=payload.copy_api_key_from,
                target_scope=row.scope,
                user_id=self.user_id,
                user_role=self.user_role,
                cipher=self.cipher,
            )
            key_updated = True
        elif "api_key" in payload.model_fields_set:
            row.api_key_ciphertext = self.cipher.encrypt(self._text(payload.api_key))
            key_updated = True

        if not row.api_key_ciphertext:
            row.credential_origin = None
        elif key_updated or endpoint_changed or has_mode_update or has_base_url_update or row.credential_origin is None:
            row.credential_origin = endpoint.endpoint_origin

        if payload.status is not None:
            row.status = payload.status
        row.updated_by = operator_id
        await self.session.commit()
        await self.session.refresh(row)
        return self._provider_item(row, catalog)

    async def delete_provider(self, row_id: int) -> None:
        """仅删除未被聊天模型引用的供应商连接。"""

        row = await self._provider(row_id, editable=True)
        linked = await self.session.scalar(
            select(AiChatModelConfig.id).where(AiChatModelConfig.provider_config_id == row.id).limit(1)
        )
        if linked is not None:
            raise AppException(status_code=409, code="AI_CHAT_PROVIDER_IN_USE", detail="请先删除该供应商下的聊天模型。")
        await self.session.delete(row)
        await self.session.commit()

    async def list_models(self) -> list[ChatModelConfigItem]:
        """列出聊天模型，批量查询目录并合并当前能力、预算与推理可选项。"""

        rows = (
            await self.session.scalars(
                self._visible(AiChatModelConfig)
                .options(selectinload(AiChatModelConfig.provider_config))
                .order_by(AiChatModelConfig.updated_at.desc())
            )
        ).all()
        if not rows:
            return []

        provider_keys = sorted({row.provider_config.provider_key for row in rows})
        model_pairs = sorted({(row.provider_config.provider_key, row.model_id) for row in rows})

        provider_catalogs = {
            item.provider_key: item
            for item in (
                await self.session.scalars(
                    select(AiChatProviderCatalog).where(AiChatProviderCatalog.provider_key.in_(provider_keys))
                )
            ).all()
        }
        model_catalogs = {
            (item.provider_key, item.model_id): item
            for item in (
                await self.session.scalars(
                    select(AiChatModelCatalog).where(
                        AiChatModelCatalog.is_current.is_(True),
                        tuple_(AiChatModelCatalog.provider_key, AiChatModelCatalog.model_id).in_(model_pairs),
                    )
                )
            ).all()
        }
        return [
            self._model_item(
                row,
                provider_catalogs.get(row.provider_config.provider_key),
                model_catalogs.get((row.provider_config.provider_key, row.model_id)),
            )
            for row in rows
        ]

    async def create_model(self, payload: ChatModelConfigCreate, *, operator_id: int) -> ChatModelConfigItem:
        """创建聊天模型；能力覆盖与受管高级参数校验在服务端完成。"""

        self._require_scope_write(payload.scope)
        model_id = payload.model_id.strip()
        self._reject_e2e_mock_model(model_id)
        provider = await self._provider(payload.provider_config_id, selectable=True)
        self._require_same_scope(payload.scope.value, provider.scope)

        provider_catalog, model_catalog = await self._load_catalog_pair(provider.provider_key, model_id)
        merge_chat_capability(model_catalog, payload.capability_override)
        protocol_key, _ = resolve_catalog_model_protocol(
            provider,
            provider_catalog,
            model_catalog,
            model_id,
            reject_unsupported=True,
        )
        assert protocol_key is not None
        advanced = self._validate_advanced(payload.advanced_config)

        row = AiChatModelConfig(
            user_id=None if payload.scope == AiLlmConfigScope.GLOBAL else self.user_id,
            scope=payload.scope.value,
            name=payload.name.strip(),
            provider_config_id=provider.id,
            model_id=model_id,
            protocol_key=protocol_key,
            advanced_config_json=advanced,
            capability_override_json=dict(payload.capability_override),
            catalog_version=model_catalog.catalog_version if model_catalog else None,
            status=RecordStatus.ACTIVE.value,
            created_by=operator_id,
            updated_by=operator_id,
        )
        row.provider_config = provider
        self.session.add(row)
        await self.session.commit()
        await self.session.refresh(row)
        row.provider_config = provider
        return self._model_item(row, provider_catalog, model_catalog)

    async def update_model(
        self,
        row_id: int,
        payload: ChatModelConfigUpdate,
        *,
        operator_id: int,
    ) -> ChatModelConfigItem:
        """更新聊天模型配置；已发起或暂停中的 Run 会通过自身快照隔离不受影响。"""

        row = await self._model(row_id, editable=True)
        provider = row.provider_config
        if payload.provider_config_id is not None:
            provider = await self._provider(payload.provider_config_id, selectable=True)
            self._require_same_scope(row.scope, provider.scope)
        model_id = payload.model_id.strip() if payload.model_id is not None else row.model_id
        self._reject_e2e_mock_model(model_id)

        override = payload.capability_override if payload.capability_override is not None else dict(row.capability_override_json or {})
        provider_catalog, model_catalog = await self._load_catalog_pair(provider.provider_key, model_id)
        merge_chat_capability(model_catalog, override)
        protocol_key, _ = resolve_catalog_model_protocol(
            provider,
            provider_catalog,
            model_catalog,
            model_id,
            reject_unsupported=True,
        )
        assert protocol_key is not None

        if payload.name is not None:
            row.name = payload.name.strip()
        row.provider_config_id = provider.id
        row.provider_config = provider
        row.model_id = model_id
        row.protocol_key = protocol_key
        row.capability_override_json = override
        row.catalog_version = model_catalog.catalog_version if model_catalog else None
        if payload.advanced_config is not None:
            row.advanced_config_json = self._validate_advanced(payload.advanced_config)
        if payload.status is not None:
            row.status = payload.status
        row.updated_by = operator_id
        await self.session.commit()
        await self.session.refresh(row)
        row.provider_config = provider
        return self._model_item(row, provider_catalog, model_catalog)

    async def delete_model(self, row_id: int) -> None:
        """删除未被活跃 Run 占用的聊天模型，并同步清理槽位绑定。"""

        row = await self._model(row_id, editable=True)
        await self._ensure_model_not_used_by_active_run(row.id)
        await self.session.execute(delete(AiChatSlotBinding).where(AiChatSlotBinding.model_config_id == row.id))
        await self.session.delete(row)
        await self.session.commit()

    async def get_binding(self, slot: str, scope: AiLlmConfigScope | None = None) -> ChatBindingItem:
        """指定 scope 时读取该范围原始绑定；缺省按个人优先、全局兜底返回。"""

        get_chat_slot_spec(slot)
        if scope is not None:
            self._require_scope_write(scope)
            user_id = None if scope == AiLlmConfigScope.GLOBAL else self.user_id
            binding = await self._binding(slot, scope.value, user_id)
            return await self._binding_item(slot, binding, inherited=False)
        personal = await self._binding(slot, AiLlmConfigScope.PERSONAL.value, self.user_id)
        binding = personal or await self._binding(slot, AiLlmConfigScope.GLOBAL.value, None)
        return await self._binding_item(slot, binding, inherited=personal is None and binding is not None)

    async def update_binding(self, slot: str, payload: ChatBindingUpdate, *, operator_id: int) -> ChatBindingItem:
        """更新聊天槽位绑定，并验证模型协议和槽位客观能力。"""

        spec = get_chat_slot_spec(slot)
        self._require_scope_write(payload.scope)
        user_id = None if payload.scope == AiLlmConfigScope.GLOBAL else self.user_id
        binding = await self._binding(slot, payload.scope.value, user_id)
        if payload.model_config_id is None:
            if binding:
                await self.session.delete(binding)
                await self.session.commit()
            return ChatBindingItem(
                slot=slot,
                slot_label=spec.label,
                binding_ready=False,
                unavailable_reason=f"尚未绑定{spec.label}模型。",
            )
        model = await self._model(payload.model_config_id, selectable=True)
        self._require_same_scope(payload.scope.value, model.scope)
        provider_catalog, model_catalog = await self._load_catalog_pair(model.provider_config.provider_key, model.model_id)
        resolve_catalog_model_protocol(
            model.provider_config,
            provider_catalog,
            model_catalog,
            model.model_id,
            reject_unsupported=True,
        )
        capability, _ = merge_chat_capability(model_catalog, model.capability_override_json or {})
        validate_chat_slot_capability(slot, capability)

        if binding is None:
            binding = AiChatSlotBinding(user_id=user_id, scope=payload.scope.value, slot=slot, created_by=operator_id)
            self.session.add(binding)
        binding.model_config_id = model.id
        binding.model_config = model
        binding.updated_by = operator_id
        await self.session.commit()
        return await self._binding_item(slot, binding, inherited=False)

    async def _ensure_model_not_used_by_active_run(self, model_config_id: int) -> None:
        """阻止删除仍需暂停恢复或正在执行的 Run 所绑定的聊天模型。"""

        active_run_id = await self.session.scalar(
            select(AiAgentRun.run_id)
            .where(
                AiAgentRun.llm_config_id == model_config_id,
                AiAgentRun.status.in_(ACTIVE_RUN_STATUSES),
            )
            .limit(1)
        )
        if active_run_id is not None:
            raise AppException(
                status_code=409,
                code="AI_CHAT_MODEL_ACTIVE_RUN_IN_USE",
                detail="当前模型仍被运行中或暂停中的智能体任务使用，请等待任务结束后再删除。",
            )

    async def _load_catalog_pair(
        self,
        provider_key: str,
        model_id: str,
    ) -> tuple[AiChatProviderCatalog | None, AiChatModelCatalog | None]:
        """读取单个供应商和模型的当前目录缓存记录。"""

        provider_catalog = await self.session.get(AiChatProviderCatalog, provider_key)
        model_catalog = await self.session.scalar(
            select(AiChatModelCatalog).where(
                AiChatModelCatalog.provider_key == provider_key,
                AiChatModelCatalog.model_id == model_id,
                AiChatModelCatalog.is_current.is_(True),
            )
        )
        return provider_catalog, model_catalog

    def _provider_item(
        self,
        row: AiChatProviderConfig,
        catalog: AiChatProviderCatalog | None,
    ) -> ChatProviderConfigItem:
        """转换供应商连接响应并脱敏凭证。"""

        secret = self.cipher.decrypt(row.api_key_ciphertext)
        default_url: str | None = None
        if catalog is not None:
            raw_default = str(catalog.api_url or catalog.default_base_url or "").strip()
            if raw_default:
                default_url = (
                    raw_default
                    if contains_url_template_placeholder(raw_default)
                    else adapt_catalog_base_url(raw_default, row.protocol_key)
                )
        return ChatProviderConfigItem(
            id=row.id,
            scope=row.scope,
            editable=self._editable(row.scope, row.user_id),
            name=row.name,
            provider_key=row.provider_key,
            provider_name=catalog.name if catalog else row.provider_key,
            protocol_key=row.protocol_key,
            endpoint_mode="fixed" if row.endpoint_mode == "fixed" else "follow_default",
            base_url=row.base_url,
            default_base_url=default_url,
            has_api_key=bool(secret),
            api_key_masked=self.cipher.mask(secret) if secret else None,
            status=row.status,
            created_at=row.created_at.isoformat() if row.created_at is not None else None,
            updated_at=row.updated_at.isoformat() if row.updated_at is not None else None,
        )

    def _model_item(
        self,
        row: AiChatModelConfig,
        provider_catalog: AiChatProviderCatalog | None,
        model_catalog: AiChatModelCatalog | None,
    ) -> ChatModelConfigItem:
        """转换模型响应，能力、预算与推理可选项均由服务端直接派生。"""

        capability, version = merge_chat_capability(model_catalog, row.capability_override_json or {})
        resolved_protocol, _ = resolve_catalog_model_protocol(
            row.provider_config,
            provider_catalog,
            model_catalog,
            row.model_id,
            reject_unsupported=False,
        )
        protocol_key = resolved_protocol or row.protocol_key
        return ChatModelConfigItem(
            id=row.id,
            scope=row.scope,
            editable=self._editable(row.scope, row.user_id),
            name=row.name,
            provider_config_id=row.provider_config_id,
            provider_name=row.provider_config.name,
            provider_key=row.provider_config.provider_key,
            protocol_key=protocol_key,
            model_id=row.model_id,
            catalog_version=version or row.catalog_version,
            capability=capability,
            capability_override=dict(row.capability_override_json or {}),
            advanced_config=dict(row.advanced_config_json or {}),
            effective_budget=build_effective_budget_item(capability, protocol_key),
            reasoning_choices=build_reasoning_choices_item(capability, protocol_key),
            status=row.status,
            created_at=row.created_at.isoformat() if row.created_at is not None else None,
            updated_at=row.updated_at.isoformat() if row.updated_at is not None else None,
        )

    async def _binding_item(
        self,
        slot: str,
        binding: AiChatSlotBinding | None,
        *,
        inherited: bool,
    ) -> ChatBindingItem:
        """转换槽位绑定状态，统一走槽位就绪判定。"""

        spec = get_chat_slot_spec(slot)
        if binding is None or binding.model_config is None:
            return ChatBindingItem(
                slot=slot,
                slot_label=spec.label,
                binding_ready=False,
                unavailable_reason=f"尚未绑定{spec.label}模型。",
            )
        model = binding.model_config
        provider = model.provider_config
        provider_catalog, model_catalog = await self._load_catalog_pair(provider.provider_key, model.model_id)
        ready, reason, supports_image_input = evaluate_chat_slot_readiness(
            slot, model, provider_catalog, model_catalog
        )
        return ChatBindingItem(
            slot=slot,
            slot_label=spec.label,
            model_config_id=model.id,
            model_name=model.name,
            provider_config_id=provider.id,
            provider_config_name=provider.name,
            provider_key=provider.provider_key,
            provider_name=provider_catalog.name if provider_catalog else provider.provider_key,
            model_id=model.model_id,
            supports_image_input=supports_image_input,
            binding_ready=ready,
            unavailable_reason=reason,
            inherited_from_global=inherited,
        )

    def _visible(self, model):  # noqa: ANN001
        """构造个人加全局可见查询。"""

        return select(model).where(
            or_(
                model.scope == AiLlmConfigScope.GLOBAL.value,
                (model.scope == AiLlmConfigScope.PERSONAL.value) & (model.user_id == self.user_id),
            )
        )

    async def _provider(self, row_id: int, *, editable: bool = False, selectable: bool = False) -> AiChatProviderConfig:
        """读取并校验聊天供应商权限。"""

        row = await self.session.get(AiChatProviderConfig, row_id)
        if row is None or not self._readable(row.scope, row.user_id):
            raise AppException(status_code=404, code="AI_CHAT_PROVIDER_NOT_FOUND", detail="聊天供应商不存在。")
        if editable and not self._editable(row.scope, row.user_id):
            raise AppException(status_code=403, code="AI_CHAT_PROVIDER_READONLY", detail="当前聊天供应商不可编辑。")
        if selectable and row.status != RecordStatus.ACTIVE.value:
            raise AppException(status_code=409, code="AI_CHAT_PROVIDER_DISABLED", detail="聊天供应商未启用。")
        return row

    async def _model(self, row_id: int, *, editable: bool = False, selectable: bool = False) -> AiChatModelConfig:
        """读取并校验聊天模型权限。"""

        row = await self.session.scalar(
            select(AiChatModelConfig)
            .where(AiChatModelConfig.id == row_id)
            .options(selectinload(AiChatModelConfig.provider_config))
        )
        if row is None or not self._readable(row.scope, row.user_id):
            raise AppException(status_code=404, code="AI_CHAT_MODEL_NOT_FOUND", detail="聊天模型不存在。")
        if editable and not self._editable(row.scope, row.user_id):
            raise AppException(status_code=403, code="AI_CHAT_MODEL_READONLY", detail="当前聊天模型不可编辑。")
        if selectable and (row.status != RecordStatus.ACTIVE.value or row.provider_config.status != RecordStatus.ACTIVE.value):
            raise AppException(status_code=409, code="AI_CHAT_MODEL_DISABLED", detail="聊天模型或供应商未启用。")
        return row

    async def _binding(self, slot: str, scope: str, user_id: int | None) -> AiChatSlotBinding | None:
        """读取绑定并预加载模型与供应商。"""

        return await self.session.scalar(
            select(AiChatSlotBinding)
            .where(
                AiChatSlotBinding.slot == slot,
                AiChatSlotBinding.scope == scope,
                AiChatSlotBinding.user_id.is_(None) if user_id is None else AiChatSlotBinding.user_id == user_id,
            )
            .options(selectinload(AiChatSlotBinding.model_config).selectinload(AiChatModelConfig.provider_config))
        )

    @classmethod
    def _validate_advanced(cls, value: dict[str, Any]) -> dict[str, Any]:
        """禁止高级参数顶层或深层覆盖协议、凭证、推理与预算受管字段。"""

        return validate_advanced_config(value)

    def _require_scope_write(self, scope: AiLlmConfigScope) -> None:
        """全局配置仅平台管理员可写。"""

        if scope == AiLlmConfigScope.GLOBAL and self.user_role != UserRole.PLATFORM_ADMIN.value:
            raise AppException(status_code=403, code="AI_CHAT_GLOBAL_ADMIN_REQUIRED", detail="只有平台管理员可以维护全局模型。")

    def _readable(self, scope: str, owner: int | None) -> bool:
        return scope == AiLlmConfigScope.GLOBAL.value or owner == self.user_id

    def _editable(self, scope: str, owner: int | None) -> bool:
        return (scope == AiLlmConfigScope.GLOBAL.value and self.user_role == UserRole.PLATFORM_ADMIN.value) or owner == self.user_id

    @staticmethod
    def _require_same_scope(expected: str, actual: str) -> None:
        if expected != actual:
            raise AppException(status_code=409, code="AI_CHAT_SCOPE_MISMATCH", detail="供应商、模型和绑定必须属于同一范围。")

    @staticmethod
    def _text(value: str | None) -> str | None:
        normalized = str(value or "").strip()
        return normalized or None

    @staticmethod
    def _reject_e2e_mock_model(model_id: str) -> None:
        from app.ai.testing.scenarios import E2E_MOCK_MODEL_PREFIXES
        from app.core.testing_environment import require_e2e_database

        if any(model_id.startswith(prefix) for prefix in E2E_MOCK_MODEL_PREFIXES):
            require_e2e_database()
