"""文件功能：负责聊天模型运行时解析、槽位查询、推理策略应用与 Run 快照构建及恢复。"""

from __future__ import annotations

from dataclasses import replace
from typing import Any, Literal

from sqlalchemy import select, tuple_
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.ai.chat_model_types import ResolvedChatModel
from app.ai.model_budget import (
    CONTEXT_WINDOW_TOKEN_DEFAULT,
    ModelRunBudget,
    derive_legacy_model_run_budget,
    derive_model_run_budget,
)
from app.ai.model_protocols import (
    CHAT_SLOT_DEFINITIONS,
    extract_model_catalog_api_url,
    extract_url_origin,
    get_chat_slot_spec,
    resolve_effective_endpoint,
    validate_advanced_config,
)
from app.core.exceptions import AppException
from app.models.ai_chat_model import AiChatModelConfig, AiChatSlotBinding
from app.models.ai_model_catalog import AiChatModelCatalog, AiChatProviderCatalog
from app.models.enums import AiLlmConfigScope, RecordStatus, UserRole
from app.schemas.model_config import ChatBindingItem, ReasoningPolicy
from app.services.ai_chat_capability_resolver import (
    derive_chat_run_budget,
    evaluate_chat_slot_readiness,
    merge_chat_capability,
    resolve_catalog_model_protocol,
    validate_chat_reasoning_policy,
    validate_chat_slot_capability,
)


class AiChatRuntimeService:
    """面向 Agent 会话、视觉分析与流式执行器的只读运行时解析服务。"""

    def __init__(self, session: AsyncSession, *, user_id: int, user_role: str = UserRole.WORKSPACE_USER.value) -> None:
        self.session = session
        self.user_id = user_id
        self.user_role = user_role

    async def resolve_bound_model(self, slot: str) -> ResolvedChatModel:
        """按个人优先、全局兜底读取指定槽位模型，校验可用性并返回不可变解析对象。"""

        get_chat_slot_spec(slot)
        binding = await self._get_slot_binding_model(slot, scope=AiLlmConfigScope.PERSONAL, user_id=self.user_id)
        if binding is None or binding.model_config is None:
            binding = await self._get_slot_binding_model(slot, scope=AiLlmConfigScope.GLOBAL, user_id=None)
        if binding is None or binding.model_config is None:
            raise AppException(
                status_code=409,
                code="AI_LLM_SLOT_UNBOUND",
                detail="当前智能体未绑定模型，请前往 AI 设置绑定后重试。",
            )
        model = binding.model_config
        if model.status != RecordStatus.ACTIVE.value:
            raise AppException(
                status_code=409,
                code="AI_LLM_SLOT_UNBOUND",
                detail="当前智能体槽位绑定的大模型配置不可用，请重新绑定。",
            )
        if model.provider_config.status != RecordStatus.ACTIVE.value:
            raise AppException(
                status_code=409,
                code="AI_LLM_SLOT_UNBOUND",
                detail="当前智能体槽位绑定的供应商配置不可用，请重新绑定。",
            )
        return await self._build_resolved_model(model, slot=slot)

    async def resolve_selectable_active_model(
        self,
        config_id: int,
        *,
        slot: str | None = None,
    ) -> ResolvedChatModel:
        """读取当前用户可选择的启用中聊天模型，并按当前目录解析不可变运行上下文。"""

        row = await self._get_selectable_model_row_or_raise(config_id)
        if row.status != RecordStatus.ACTIVE.value:
            raise AppException(status_code=409, code="AI_LLM_CONFIG_DISABLED", detail="只能选择启用中的大模型配置。")
        if row.provider_config.status != RecordStatus.ACTIVE.value:
            raise AppException(
                status_code=409,
                code="AI_LLM_PROVIDER_CONFIG_DISABLED",
                detail="只能选择供应商可用的大模型配置。",
            )
        return await self._build_resolved_model(row, slot=slot)

    def apply_reasoning_policy(
        self,
        resolved: ResolvedChatModel,
        *,
        slot: str,
        reasoning: ReasoningPolicy,
    ) -> ResolvedChatModel:
        """校验推理策略并返回附带该策略的新不可变解析对象。"""

        validate_chat_reasoning_policy(slot, resolved.protocol_key, resolved.capability, reasoning)
        return replace(resolved, reasoning=reasoning)

    async def restore_from_run_snapshot(
        self,
        config_id: int,
        snapshot: dict[str, Any],
        *,
        slot: str,
    ) -> ResolvedChatModel:
        """从 Run 不可变快照恢复冻结端点、协议与参数，仅复核权限、启停、连接绑定与源站未漂移。"""

        _ = slot
        row = await self._get_selectable_model_row_or_raise(config_id)
        if row.status != RecordStatus.ACTIVE.value:
            raise AppException(status_code=409, code="AI_LLM_CONFIG_DISABLED", detail="只能恢复启用中的大模型配置。")
        provider = row.provider_config
        if provider is None or provider.status != RecordStatus.ACTIVE.value:
            raise AppException(
                status_code=409,
                code="AI_LLM_PROVIDER_CONFIG_DISABLED",
                detail="该运行绑定的供应商连接已停用，无法继续恢复。",
            )

        snapshot_provider_id = snapshot.get("provider_config_id")
        if snapshot_provider_id is not None and int(snapshot_provider_id) != provider.id:
            raise AppException(
                status_code=409,
                code="AI_LLM_RUN_SNAPSHOT_ENDPOINT_DRIFT",
                detail="该运行绑定的模型已更换供应商连接，无法继续恢复，请发起新对话。",
            )
        snapshot_provider_key = str(snapshot.get("provider_key") or "").strip()
        if snapshot_provider_key and snapshot_provider_key != provider.provider_key:
            raise AppException(
                status_code=409,
                code="AI_LLM_RUN_SNAPSHOT_ENDPOINT_DRIFT",
                detail="该运行绑定的供应商身份已变化，无法继续恢复，请发起新对话。",
            )

        provider_catalog = await self.session.get(AiChatProviderCatalog, provider.provider_key)
        snapshot_origin = str(snapshot.get("endpoint_origin") or "").strip() or None
        current_mode = getattr(provider, "endpoint_mode", None) or ("fixed" if str(provider.base_url or "").strip() else "follow_default")
        current_cred_origin = getattr(provider, "credential_origin", None)

        if snapshot_origin is not None:
            if provider.api_key_ciphertext and current_cred_origin and current_cred_origin != snapshot_origin:
                raise AppException(
                    status_code=409,
                    code="AI_LLM_RUN_SNAPSHOT_ENDPOINT_DRIFT",
                    detail="该运行绑定的凭证目标源站已变更，无法继续恢复，请发起新对话。",
                )
            if current_mode == "fixed":
                fixed_origin = extract_url_origin(provider.base_url)
                if fixed_origin != snapshot_origin:
                    raise AppException(
                        status_code=409,
                        code="AI_LLM_RUN_SNAPSHOT_ENDPOINT_DRIFT",
                        detail="该运行绑定的固定请求地址已变更，无法继续恢复，请发起新对话。",
                    )

        restored_model_id = str(snapshot.get("model_id") or row.model_id).strip()
        restored_protocol = str(snapshot.get("protocol_key") or row.protocol_key).strip()
        if "endpoint_mode" in snapshot:
            restored_endpoint_mode = str(snapshot.get("endpoint_mode") or "follow_default")
            restored_base_url = snapshot.get("endpoint_base_url")
            restored_origin = snapshot_origin
            restored_official = bool(snapshot.get("is_official_direct", False))
            restored_source = snapshot.get("catalog_endpoint_source") or "sdk_default"
        else:
            # 历史旧快照缺少冻结端点字段时，按当前连接与供应商目录补全一次。
            endpoint = resolve_effective_endpoint(
                provider_key=provider.provider_key,
                protocol_key=restored_protocol,
                endpoint_mode=current_mode,
                fixed_base_url=provider.base_url,
                provider_catalog_api_url=provider_catalog.api_url if provider_catalog else None,
                has_api_key=bool(provider.api_key_ciphertext),
                credential_origin=current_cred_origin,
                enforce_origin_drift=True,
            )
            restored_endpoint_mode = current_mode
            restored_base_url = endpoint.base_url
            restored_origin = endpoint.endpoint_origin
            restored_official = endpoint.is_official_direct
            restored_source = endpoint.endpoint_source

        raw_capability = snapshot.get("model_capability_json")
        if isinstance(raw_capability, dict) and raw_capability:
            restored_capability = dict(raw_capability)
        else:
            restored_capability = {"supports_tool_call": True, "supports_image_input": bool(snapshot.get("supports_image_input", False))}
        if "supports_image_input" in snapshot and "supports_image_input" not in restored_capability:
            restored_capability["supports_image_input"] = bool(snapshot["supports_image_input"])

        raw_advanced = snapshot.get("advanced_config_json")
        restored_advanced = validate_advanced_config(
            dict(raw_advanced) if isinstance(raw_advanced, dict) else dict(row.advanced_config_json or {})
        )
        fallback_budget = derive_chat_run_budget(restored_capability, restored_protocol)
        restored_budget = self._restore_budget_from_snapshot(snapshot, fallback_budget)
        restored_reasoning = self._restore_reasoning_from_snapshot(snapshot)
        return ResolvedChatModel(
            id=row.id,
            scope=row.scope,
            name=str(snapshot.get("name") or row.name),
            status=row.status,
            provider_config_id=provider.id,
            provider_config_name=provider.name,
            provider_key=provider.provider_key,
            provider_name=provider_catalog.name if provider_catalog else provider.provider_key,
            provider_status=provider.status,
            base_url=restored_base_url,
            api_key_ciphertext=provider.api_key_ciphertext,
            model_id=restored_model_id,
            protocol_key=restored_protocol,
            catalog_version=snapshot.get("catalog_version") or row.catalog_version,
            capability=restored_capability,
            advanced_config=restored_advanced,
            budget=restored_budget,
            reasoning=restored_reasoning,
            endpoint_mode=restored_endpoint_mode,
            endpoint_origin=restored_origin,
            is_official_direct=restored_official,
            catalog_endpoint_source=restored_source,
        )

    def build_session_llm_metadata(
        self,
        resolved: ResolvedChatModel,
        *,
        selection_kind: Literal["explicit_config", "slot_binding", "run_override"],
    ) -> dict[str, Any]:
        """构造保存在会话 metadata 中的精简模型身份。"""

        return {
            "selection_kind": selection_kind,
            "config_id": resolved.id,
            "scope": resolved.scope,
            "name": resolved.name,
            "provider_config_id": resolved.provider_config_id,
            "provider_config_name": resolved.provider_config_name,
            "provider_key": resolved.provider_key,
            "provider_label": resolved.provider_name,
            "model_id": resolved.model_id,
            "model_type": "chat",
            "supports_image_input": resolved.supports_image_input,
        }

    def build_run_llm_snapshot(
        self,
        resolved: ResolvedChatModel,
        *,
        selection_kind: Literal["explicit_config", "slot_binding", "run_override"],
    ) -> dict[str, Any]:
        """构建不含供应商密钥的不可变 Run 快照。"""

        reasoning = resolved.reasoning
        reasoning_mode = (
            "disabled"
            if reasoning.mode == "disabled"
            else "enabled"
            if reasoning.mode in {"effort", "budget_tokens"}
            else "auto"
        )
        reasoning_level = str(reasoning.value) if reasoning.mode == "effort" else None
        reasoning_budget_tokens = int(reasoning.value) if reasoning.mode == "budget_tokens" and reasoning.value else None

        return {
            **self.build_session_llm_metadata(resolved, selection_kind=selection_kind),
            "reasoning_mode": reasoning_mode,
            "reasoning_level": reasoning_level,
            "context_window_tokens": resolved.budget.context_window_tokens,
            "budget_policy_version": resolved.budget.budget_policy_version,
            "required_model_context_tokens": resolved.budget.required_model_context_tokens,
            "request_output_tokens": resolved.budget.max_output_tokens,
            "runtime_headroom_tokens": resolved.budget.runtime_headroom_tokens,
            "compression_trigger_tokens": resolved.budget.compression_trigger_tokens,
            "compression_target_tokens": resolved.budget.compression_target_tokens,
            "model_max_output_tokens": int(resolved.capability.get("output_tokens") or resolved.budget.max_output_tokens),
            "history_token_ratio": 1.0,
            "compression_target_ratio": resolved.budget.compression_target_ratio,
            "advanced_config_json": dict(resolved.advanced_config),
            "model_capability_json": dict(resolved.capability),
            "usage_policy_json": {"reasoning": reasoning.model_dump(mode="json")},
            "reasoning_budget_tokens": reasoning_budget_tokens,
            "protocol_key": resolved.protocol_key,
            "catalog_version": resolved.catalog_version,
            "base_url_configured": bool(resolved.base_url),
            "endpoint_mode": resolved.endpoint_mode,
            "endpoint_base_url": resolved.base_url,
            "endpoint_origin": resolved.endpoint_origin,
            "is_official_direct": resolved.is_official_direct,
            "catalog_endpoint_source": resolved.catalog_endpoint_source,
        }

    async def get_slot_binding_lookup(self) -> dict[str, ChatBindingItem]:
        """批量查询并折叠全部聊天槽位绑定状态，个人绑定优先于全局绑定。"""

        personal_bindings = (
            await self.session.scalars(
                select(AiChatSlotBinding)
                .where(
                    AiChatSlotBinding.scope == AiLlmConfigScope.PERSONAL.value,
                    AiChatSlotBinding.user_id == self.user_id,
                )
                .options(selectinload(AiChatSlotBinding.model_config).selectinload(AiChatModelConfig.provider_config))
            )
        ).all()
        global_bindings = (
            await self.session.scalars(
                select(AiChatSlotBinding)
                .where(
                    AiChatSlotBinding.scope == AiLlmConfigScope.GLOBAL.value,
                    AiChatSlotBinding.user_id.is_(None),
                )
                .options(selectinload(AiChatSlotBinding.model_config).selectinload(AiChatModelConfig.provider_config))
            )
        ).all()

        models = [
            binding.model_config
            for binding in [*global_bindings, *personal_bindings]
            if binding.model_config is not None
        ]
        provider_keys = sorted({model.provider_config.provider_key for model in models})
        model_pairs = sorted({(model.provider_config.provider_key, model.model_id) for model in models})

        provider_catalogs = (
            {
                item.provider_key: item
                for item in (
                    await self.session.scalars(
                        select(AiChatProviderCatalog).where(AiChatProviderCatalog.provider_key.in_(provider_keys))
                    )
                ).all()
            }
            if provider_keys
            else {}
        )
        model_catalogs = (
            {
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
            if model_pairs
            else {}
        )

        result: dict[str, ChatBindingItem] = {
            slot: ChatBindingItem(
                slot=slot,
                slot_label=spec.label,
                binding_ready=False,
                unavailable_reason=f"尚未绑定{spec.label}模型。",
            )
            for slot, spec in CHAT_SLOT_DEFINITIONS.items()
        }

        for binding in global_bindings:
            self._apply_binding(
                result,
                binding,
                inherited=True,
                provider_catalogs=provider_catalogs,
                model_catalogs=model_catalogs,
            )
        for binding in personal_bindings:
            self._apply_binding(
                result,
                binding,
                inherited=False,
                provider_catalogs=provider_catalogs,
                model_catalogs=model_catalogs,
            )
        return result

    def _apply_binding(
        self,
        result: dict[str, ChatBindingItem],
        binding: AiChatSlotBinding,
        *,
        inherited: bool,
        provider_catalogs: dict[str, AiChatProviderCatalog],
        model_catalogs: dict[tuple[str, str], AiChatModelCatalog],
    ) -> None:
        """将单条槽位绑定折叠为 ChatBindingItem。"""

        spec = CHAT_SLOT_DEFINITIONS.get(binding.slot)
        if spec is None:
            return
        model = binding.model_config
        if model is None:
            result[binding.slot] = ChatBindingItem(
                slot=binding.slot,
                slot_label=spec.label,
                binding_ready=False,
                unavailable_reason=f"尚未绑定{spec.label}模型。",
                inherited_from_global=inherited,
            )
            return
        provider = model.provider_config
        provider_catalog = provider_catalogs.get(provider.provider_key)
        model_catalog = model_catalogs.get((provider.provider_key, model.model_id))
        ready, reason, supports_image_input = evaluate_chat_slot_readiness(
            binding.slot,
            model,
            provider_catalog,
            model_catalog,
        )
        result[binding.slot] = ChatBindingItem(
            slot=binding.slot,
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

    async def _build_resolved_model(self, row: AiChatModelConfig, *, slot: str | None) -> ResolvedChatModel:
        """按当前目录与用户覆盖合并只读能力与预算，绝不回写 ORM 对象。"""

        provider = row.provider_config
        provider_catalog = await self.session.get(AiChatProviderCatalog, provider.provider_key)
        model_catalog = await self.session.scalar(
            select(AiChatModelCatalog).where(
                AiChatModelCatalog.provider_key == provider.provider_key,
                AiChatModelCatalog.model_id == row.model_id,
                AiChatModelCatalog.is_current.is_(True),
            )
        )
        capability, version = merge_chat_capability(model_catalog, row.capability_override_json or {})
        protocol_key, _ = resolve_catalog_model_protocol(
            provider,
            provider_catalog,
            model_catalog,
            row.model_id,
            reject_unsupported=True,
        )
        assert protocol_key is not None
        if slot:
            validate_chat_slot_capability(slot, capability)
        budget = derive_chat_run_budget(capability, protocol_key)
        endpoint_mode = getattr(provider, "endpoint_mode", None) or (
            "fixed" if str(provider.base_url or "").strip() else "follow_default"
        )
        model_api_url = extract_model_catalog_api_url(model_catalog.source_json if model_catalog else None)
        endpoint = resolve_effective_endpoint(
            provider_key=provider.provider_key,
            protocol_key=protocol_key,
            endpoint_mode=endpoint_mode,
            fixed_base_url=provider.base_url,
            provider_catalog_api_url=provider_catalog.api_url if provider_catalog else None,
            model_catalog_api_url=model_api_url,
            has_api_key=bool(provider.api_key_ciphertext),
            credential_origin=getattr(provider, "credential_origin", None),
            enforce_origin_drift=True,
        )
        advanced_config = validate_advanced_config(dict(row.advanced_config_json or {}))

        return ResolvedChatModel(
            id=row.id,
            scope=row.scope,
            name=row.name,
            status=row.status,
            provider_config_id=provider.id,
            provider_config_name=provider.name,
            provider_key=provider.provider_key,
            provider_name=provider_catalog.name if provider_catalog else provider.provider_key,
            provider_status=provider.status,
            base_url=endpoint.base_url,
            api_key_ciphertext=provider.api_key_ciphertext,
            model_id=row.model_id,
            protocol_key=protocol_key,
            catalog_version=version or row.catalog_version,
            capability=capability,
            advanced_config=advanced_config,
            budget=budget,
            endpoint_mode=endpoint_mode,
            endpoint_origin=endpoint.endpoint_origin,
            is_official_direct=endpoint.is_official_direct,
            catalog_endpoint_source=endpoint.endpoint_source,
        )

    async def _get_selectable_model_row_or_raise(self, config_id: int) -> AiChatModelConfig:
        """读取当前用户可用（个人归属或全局）的聊天模型配置行。"""

        row = await self.session.scalar(
            select(AiChatModelConfig)
            .where(AiChatModelConfig.id == config_id)
            .options(selectinload(AiChatModelConfig.provider_config))
        )
        if row is None:
            raise AppException(status_code=404, code="AI_LLM_CONFIG_NOT_FOUND", detail="大模型配置不存在。")
        if row.scope == AiLlmConfigScope.PERSONAL.value and row.user_id != self.user_id:
            raise AppException(status_code=404, code="AI_LLM_CONFIG_NOT_FOUND", detail="大模型配置不存在。")
        if row.scope not in {AiLlmConfigScope.GLOBAL.value, AiLlmConfigScope.PERSONAL.value}:
            raise AppException(status_code=404, code="AI_LLM_CONFIG_NOT_FOUND", detail="大模型配置不存在。")
        return row

    async def _get_slot_binding_model(
        self,
        slot: str,
        *,
        scope: AiLlmConfigScope,
        user_id: int | None,
    ) -> AiChatSlotBinding | None:
        """读取指定范围和用户的槽位绑定行。"""

        return await self.session.scalar(
            select(AiChatSlotBinding)
            .where(
                AiChatSlotBinding.scope == scope.value,
                AiChatSlotBinding.user_id.is_(None) if user_id is None else AiChatSlotBinding.user_id == user_id,
                AiChatSlotBinding.slot == slot,
            )
            .options(selectinload(AiChatSlotBinding.model_config).selectinload(AiChatModelConfig.provider_config))
        )

    @staticmethod
    def _restore_budget_from_snapshot(snapshot: dict[str, Any], fallback: ModelRunBudget) -> ModelRunBudget:
        """优先沿用 Run 快照中的绝对预算与版本，旧快照退回对应推导逻辑。"""

        context_window_tokens = int(snapshot.get("context_window_tokens") or fallback.context_window_tokens or CONTEXT_WINDOW_TOKEN_DEFAULT)
        policy_version = str(snapshot.get("budget_policy_version") or "").strip()
        if policy_version:
            output_tokens = int(snapshot.get("request_output_tokens") or snapshot.get("request_max_output_tokens") or snapshot.get("max_output_tokens") or fallback.max_output_tokens)
            headroom = int(snapshot.get("runtime_headroom_tokens") if snapshot.get("runtime_headroom_tokens") is not None else fallback.runtime_headroom_tokens)
            trigger = int(snapshot.get("compression_trigger_tokens") or context_window_tokens)
            target = int(snapshot.get("compression_target_tokens") or fallback.compression_target_tokens)
            required = int(snapshot.get("required_model_context_tokens") or (context_window_tokens + output_tokens))
            return ModelRunBudget(
                budget_policy_version=policy_version,
                context_window_tokens=context_window_tokens,
                max_output_tokens=output_tokens,
                required_model_context_tokens=required,
                runtime_headroom_tokens=headroom,
                compression_trigger_tokens=trigger,
                compression_target_tokens=target,
                context_input_budget_tokens=context_window_tokens,
                compression_target_ratio=target / max(1, context_window_tokens),
                safety_margin_tokens=headroom,
            )
        if "max_output_tokens" in snapshot or "request_max_output_tokens" in snapshot:
            legacy = derive_legacy_model_run_budget(
                context_window_tokens,
                provider_output_limit=snapshot.get("model_max_output_tokens"),
            )
            explicit_output = snapshot.get("request_max_output_tokens") or snapshot.get("max_output_tokens")
            if isinstance(explicit_output, int) and explicit_output > 0:
                return replace(legacy, max_output_tokens=explicit_output)
            return legacy
        return derive_model_run_budget(
            context_window_tokens,
            provider_output_limit=snapshot.get("model_max_output_tokens"),
        )

    @staticmethod
    def _restore_reasoning_from_snapshot(snapshot: dict[str, Any]) -> ReasoningPolicy:
        """从 Run 快照还原当时选定的推理策略。"""

        usage_policy = snapshot.get("usage_policy_json")
        if isinstance(usage_policy, dict) and isinstance(usage_policy.get("reasoning"), dict):
            return ReasoningPolicy.model_validate(usage_policy["reasoning"])
        budget_tokens = snapshot.get("reasoning_budget_tokens")
        if isinstance(budget_tokens, int) and budget_tokens > 0:
            return ReasoningPolicy(mode="budget_tokens", value=budget_tokens)
        mode = str(snapshot.get("reasoning_mode") or "auto")
        if mode == "disabled":
            return ReasoningPolicy(mode="disabled")
        if mode == "enabled":
            level = snapshot.get("reasoning_level") or snapshot.get("thinking_effort") or "medium"
            return ReasoningPolicy(mode="effort", value=str(level))
        return ReasoningPolicy(mode="auto")
