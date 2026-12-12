"""文件功能：管理无状态预览 artifact 的构建、持久化与签名地址生成。"""

from __future__ import annotations

import logging
import time
import uuid
from datetime import UTC, datetime
from typing import Literal
from urllib.parse import urlencode

from sqlalchemy.ext.asyncio import AsyncSession

from app.services.workspace_ticket import ticket_grant, verify_ticket
from app.core.config import get_settings
from app.core.exceptions import AppException
from app.models.page import Page
from app.schemas.project import normalize_project_build_extra_assets_config
from app.schemas.release import (
    PreviewArtifactAccessRenewalResponse,
    PreviewArtifactReleaseResponse,
    PreviewArtifactResponse,
    PreviewEntryDescriptor,
)
from app.services.asset_binding_service import OWNER_KIND_PREVIEW_ARTIFACT, AssetBindingService
from app.services.project_artifact_builder import (
    ArtifactSnapshotProfile,
    AssetDeliveryMode,
    ProjectArtifactBuilder,
    ProjectPageModuleOverride,
)
from app.services.runtime_artifact_store import RuntimeArtifactStore
from app.services.token_service import TokenService

logger = logging.getLogger(__name__)

PreviewArtifactKind = Literal["preview_artifact", "page_visual_edit_preview"]


def _parse_manifest_owner_id(raw: object) -> int | None:
    """把 manifest 归属信息中的 ID 解析为正整数；缺失或非法返回 None，由调用方 fail-closed。"""

    if raw is None:
        return None
    try:
        value = int(str(raw).strip())
    except (TypeError, ValueError):
        return None
    return value if value > 0 else None


class PreviewService:
    """项目/页面预览服务，负责构建短生命周期 preview artifact。"""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.artifact_builder = ProjectArtifactBuilder(session)

    async def create_preview_artifact(
        self,
        *,
        project_id: int,
        entry_descriptor: PreviewEntryDescriptor | None,
        tenant_id: str,
        page_module_overrides: dict[str, ProjectPageModuleOverride] | None = None,
        transient_pages: list[Page] | None = None,
        runtime_routes_override: dict[str, object] | None = None,
        asset_delivery_mode: AssetDeliveryMode = "public",
        asset_base_url_override: str | None = None,
        artifact_kind: PreviewArtifactKind = "preview_artifact",
        manifest_extensions: dict[str, object] | None = None,
        snapshot_profile: ArtifactSnapshotProfile = "full",
    ) -> PreviewArtifactResponse:
        """基于项目当前状态创建无状态预览 artifact，并返回带签名的预览入口。

        ``manifest_extensions`` 仅供 Backend 内部的专用预览能力附加版本化元数据，
        不允许覆盖标准 manifest 字段。
        """

        settings = get_settings()
        artifact_id = f"rt_{uuid.uuid4().hex}"
        snapshot_started_at = time.perf_counter()
        snapshot = await self.artifact_builder.build_snapshot(
            project_id=project_id,
            entry_descriptor=entry_descriptor,
            page_module_overrides=page_module_overrides,
            transient_pages=transient_pages,
            **({"runtime_routes_override": runtime_routes_override} if runtime_routes_override is not None else {}),
            asset_delivery_mode=asset_delivery_mode,
            asset_snapshot_mode="referenced" if snapshot_profile == "page_diagnostics" else "all",
            snapshot_profile=snapshot_profile,
            asset_base_url_override=asset_base_url_override,
            artifact_id=artifact_id,
        )
        snapshot_duration_ms = round((time.perf_counter() - snapshot_started_at) * 1000, 2)
        entry_descriptor_payload = snapshot.entry_descriptor.model_dump(mode="python", exclude_none=True)

        manifest: dict[str, object] = {
            "artifact_kind": artifact_kind,
            "tenant_id": tenant_id,
            "workspace_grant": await ticket_grant(self.session, snapshot.project.workspace_id),
            "preview_kind": snapshot.preview_kind,
            "owner_scope": {
                "scope_type": "project",
                "project_id": str(project_id),
                "workspace_id": str(snapshot.project.workspace_id),
            },
            "entry_descriptor": entry_descriptor_payload,
            "entry_page": snapshot.entry_page,
            "asset_base_url": snapshot.asset_base_url,
            "modules": snapshot.modules_metadata,
            "assets": snapshot.asset_mapping,
            "asset_metadata": snapshot.asset_metadata,
        }
        merged_extensions: dict[str, object] = dict(manifest_extensions or {})
        self._append_manifest_extensions(manifest, merged_extensions)
        artifact_store_started_at = time.perf_counter()
        await RuntimeArtifactStore().put_artifact(
            tenant_id=tenant_id,
            workspace_id=snapshot.project.workspace_id,
            project_id=project_id,
            artifact_kind=artifact_kind,
            artifact_id=artifact_id,
            manifest=manifest,
            config_bundle=snapshot.config_bundle,
            modules_data=snapshot.modules_data,
        )
        artifact_store_duration_ms = round((time.perf_counter() - artifact_store_started_at) * 1000, 2)
        trace_id = f"req-{uuid.uuid4().hex[:8]}"
        now_ts = int(time.time())
        token_ttl_seconds = settings.runtime_preview_token_ttl_seconds
        preview_token = TokenService.generate_preview_context_token(
            workspace_grant=manifest.get("workspace_grant"),
            tenant_id=tenant_id,
            artifact_id=artifact_id,
            preview_kind=snapshot.preview_kind,
            scope_type="project",
            workspace_id=snapshot.project.workspace_id,
            project_id=project_id,
            entry_descriptor=entry_descriptor_payload,
            asset_base_url=snapshot.asset_base_url,
            trace_id=trace_id,
            expires_in_seconds=token_ttl_seconds,
        )
        token_expires_at = datetime.fromtimestamp(now_ts + token_ttl_seconds, tz=UTC).isoformat()
        artifact_expires_at_dt = datetime.fromtimestamp(now_ts + settings.runtime_preview_artifact_ttl_seconds, tz=UTC)
        artifact_expires_at = artifact_expires_at_dt.isoformat()
        bound_asset_metadata = ProjectArtifactBuilder.filter_preview_bound_asset_metadata(
            asset_metadata=snapshot.asset_metadata,
            modules_data=snapshot.modules_data,
            config_bundle=snapshot.config_bundle,
            extra_asset_names=normalize_project_build_extra_assets_config(
                snapshot.project.build_extra_assets_json
            ).asset_names,
        )
        await AssetBindingService(self.session).bind_preview_artifact_model3d_assets(
            workspace_id=snapshot.project.workspace_id,
            artifact_id=artifact_id,
            asset_metadata=bound_asset_metadata,
            expires_at=artifact_expires_at_dt,
        )
        logger.info(
            "预览 artifact 创建完成。",
            extra={
                "event": "preview.artifact.created",
                "trace_id": trace_id,
                "artifact_id": artifact_id,
                "project_id": project_id,
                "workspace_id": snapshot.project.workspace_id,
                "module_count": len(snapshot.modules_data),
                "asset_count": len(snapshot.asset_mapping),
                "snapshot_profile": snapshot_profile,
                "snapshot_duration_ms": snapshot_duration_ms,
                "artifact_store_duration_ms": artifact_store_duration_ms,
            },
        )
        preview_url = (
            f"{settings.backend_public_base_url.rstrip('/')}/preview/artifacts/"
            f"{artifact_id}?{urlencode({'token': preview_token})}"
        )

        return PreviewArtifactResponse(
            preview_url=preview_url,
            artifact_id=artifact_id,
            preview_kind=snapshot.preview_kind,
            entry_descriptor=snapshot.entry_descriptor,
            viewport_width=snapshot.page_config.width,
            viewport_height=snapshot.page_config.height,
            project_id=project_id,
            workspace_id=snapshot.project.workspace_id,
            expires_at=token_expires_at,
            artifact_expires_at=artifact_expires_at,
        )

    async def renew_preview_access(
        self,
        *,
        artifact_id: str,
        user_id: int,
    ) -> PreviewArtifactAccessRenewalResponse:
        """为现有有效的 preview artifact 续签短期预览票据 P，重新校验项目与工作空间访问权限。"""

        store = RuntimeArtifactStore()
        manifest = await store.get_manifest(artifact_id)
        if manifest is None:
            raise AppException(
                status_code=410,
                code="PREVIEW_ARTIFACT_EXPIRED",
                detail="预览 artifact 已过期或不存在，请重新创建预览。",
            )

        owner_scope = manifest.get("owner_scope") or {}
        project_id = _parse_manifest_owner_id(owner_scope.get("project_id"))
        workspace_id = _parse_manifest_owner_id(owner_scope.get("workspace_id"))
        if project_id is not None:
            from app.services.project_service import ProjectService
            await ProjectService(self.session).get(project_id, user_id=user_id)
        elif workspace_id is not None:
            from app.services.workspace_service import WorkspaceService
            await WorkspaceService(self.session).ensure_access(workspace_id, user_id=user_id)
        else:
            # fail-closed：快照缺少可校验的归属信息时不得签发票据，避免出现无授权依据的预览入口。
            raise AppException(
                status_code=404,
                code="FILE_NOT_FOUND",
                detail="预览快照缺少归属信息，无法确认访问权限。",
                headers={"Cache-Control": "no-store"},
            )

        if isinstance(self.session.info, dict) and self.session.info.get("workspace_actor"):
            await verify_ticket(self.session, manifest, actor=user_id)
        settings = get_settings()
        now_ts = int(time.time())
        token_ttl_seconds = settings.runtime_preview_token_ttl_seconds
        trace_id = f"req-{uuid.uuid4().hex[:8]}"
        tenant_id = f"tenant_{user_id}"
        artifact_expires_at = manifest.get("artifact_expires_at")
        if artifact_expires_at:
            try:
                artifact_expires_ts = int(datetime.fromisoformat(str(artifact_expires_at)).timestamp())
            except (TypeError, ValueError):
                raise AppException(
                    410, "PREVIEW_ARTIFACT_EXPIRED", "预览 artifact 已过期。", headers={"Cache-Control": "no-store"},
                ) from None
            remaining = artifact_expires_ts - now_ts
            if remaining <= 0:
                raise AppException(410, "PREVIEW_ARTIFACT_EXPIRED", "预览 artifact 已过期。", headers={"Cache-Control": "no-store"})
            token_ttl_seconds = min(token_ttl_seconds, remaining)
        scope_type = str(owner_scope.get("scope_type") or "project")
        extra_claims = {
            key: manifest.get(key, owner_scope.get(key)) for key in (
                "component_preview_mode", "component_code", "component_version_no",
                "runtime_kit_component_name", "runtime_kit_manifest_version", "asset_id",
            )
        }
        if scope_type in {"workspace_component", "runtime_kit_component"}:
            extra_claims["component_source"] = "runtime_kit" if scope_type == "runtime_kit_component" else "workspace_component"

        preview_token = TokenService.generate_preview_context_token(
            workspace_grant=manifest.get("workspace_grant"),
            tenant_id=tenant_id,
            artifact_id=artifact_id,
            preview_kind=str(manifest.get("preview_kind") or "project"),
            scope_type=scope_type,
            workspace_id=workspace_id or 0,
            project_id=project_id,
            entry_descriptor=manifest.get("entry_descriptor") or {},
            asset_base_url=str(manifest.get("asset_base_url") or ""),
            trace_id=trace_id,
            expires_in_seconds=token_ttl_seconds,
            **extra_claims,
        )

        token_expires_at = datetime.fromtimestamp(now_ts + token_ttl_seconds, tz=UTC).isoformat()
        preview_url = (
            f"{settings.backend_public_base_url.rstrip('/')}/preview/artifacts/"
            f"{artifact_id}?{urlencode({'token': preview_token})}"
        )

        return PreviewArtifactAccessRenewalResponse(
            preview_url=preview_url,
            token=preview_token,
            expires_at=token_expires_at,
            artifact_id=artifact_id,
            artifact_expires_at=str(artifact_expires_at) if artifact_expires_at else None,
        )

    async def release_preview_artifact(
        self,
        *,
        artifact_id: str,
        user_id: int,
    ) -> PreviewArtifactReleaseResponse:
        """显式失效预览 artifact 并释放其持有的预览资源占用（不影响构建或渲染绑定）。"""

        normalized_artifact_id = str(artifact_id or "").strip()
        if not normalized_artifact_id:
            raise AppException(status_code=400, code="PREVIEW_ARTIFACT_ID_INVALID", detail="预览 artifact_id 不能为空。")

        store = RuntimeArtifactStore()
        manifest = await store.get_manifest(normalized_artifact_id)
        if manifest and isinstance(self.session.info, dict) and self.session.info.get("workspace_actor"):
            await verify_ticket(self.session, manifest, actor=user_id)
        binding_service = AssetBindingService(self.session)
        bound_workspace_ids = await binding_service.list_workspace_ids_for_owner(
            OWNER_KIND_PREVIEW_ARTIFACT,
            normalized_artifact_id,
        )
        if manifest is None and not bound_workspace_ids:
            return PreviewArtifactReleaseResponse(
                artifact_id=normalized_artifact_id,
                released_binding_count=0,
                artifact_deleted=False,
            )

        from app.services.project_service import ProjectService
        from app.services.workspace_service import WorkspaceService

        verified_workspace_ids: set[int] = set()
        if manifest is not None:
            owner_scope = manifest.get("owner_scope") or {}
            project_id = _parse_manifest_owner_id(owner_scope.get("project_id"))
            workspace_id = _parse_manifest_owner_id(owner_scope.get("workspace_id"))
            if project_id is not None:
                project_item = await ProjectService(self.session).get(project_id, user_id=user_id)
                verified_workspace_ids.add(int(project_item.workspace_id))
                if workspace_id is not None:
                    verified_workspace_ids.add(workspace_id)
            elif workspace_id is not None:
                await WorkspaceService(self.session).ensure_access(workspace_id, user_id=user_id)
                verified_workspace_ids.add(workspace_id)
            else:
                raise AppException(
                    status_code=404,
                    code="FILE_NOT_FOUND",
                    detail="预览快照缺少归属信息，无法确认访问权限。",
                    headers={"Cache-Control": "no-store"},
                )

        workspace_service = WorkspaceService(self.session)
        for wid in bound_workspace_ids:
            if wid in verified_workspace_ids:
                continue
            await workspace_service.ensure_access(wid, user_id=user_id)
            verified_workspace_ids.add(wid)

        deleted_keys = await store.delete_artifact(normalized_artifact_id)
        released_count = await binding_service.release_owner(
            OWNER_KIND_PREVIEW_ARTIFACT,
            normalized_artifact_id,
        )
        await self.session.commit()
        return PreviewArtifactReleaseResponse(
            artifact_id=normalized_artifact_id,
            released_binding_count=released_count,
            artifact_deleted=deleted_keys > 0,
        )

    @staticmethod
    def _append_manifest_extensions(
        manifest: dict[str, object],
        extensions: dict[str, object] | None,
    ) -> None:
        """把专用预览元数据合并到 manifest，并拒绝覆盖标准字段。

        Args:
            manifest: 已包含标准字段的预览 manifest。
            extensions: 由 Backend 内部服务构造的附加字段。
        """

        if not extensions:
            return
        conflicting_keys = sorted(set(manifest).intersection(extensions))
        if conflicting_keys:
            raise ValueError(f"preview manifest 扩展不能覆盖标准字段：{', '.join(conflicting_keys)}")
        manifest.update(extensions)

    async def _build_workspace_asset_mapping(
        self,
        workspace_id: int,
    ) -> tuple[dict[str, str], dict[str, dict[str, object]]]:
        """构建 preview manifest 的资源映射与资源渲染元数据。"""

        return await self.artifact_builder.build_workspace_asset_snapshot(workspace_id)

    async def _build_release_module_graph(
        self,
        pages: list[Page],
        *,
        manifest_page_paths: set[str] | None = None,
    ) -> tuple[dict[str, dict[str, str]], list[dict[str, str]]]:
        """按页面入口递归收集页面与组件版本的完整模块图。"""

        return await self.artifact_builder.build_release_module_graph(
            pages,
            manifest_page_paths=manifest_page_paths,
        )

    @staticmethod
    def _append_release_module(
        *,
        modules_metadata: dict[str, dict[str, str]],
        modules_data_by_path: dict[str, dict[str, str]],
        logical_path: str,
        content: str,
        include_in_manifest: bool,
    ) -> None:
        """将一个逻辑模块快照追加到 release_modules，并按需登记到 manifest。"""

        ProjectArtifactBuilder.append_release_module(
            modules_metadata=modules_metadata,
            modules_data_by_path=modules_data_by_path,
            logical_path=logical_path,
            content=content,
            include_in_manifest=include_in_manifest,
        )

    @staticmethod
    def _build_component_logical_path(component_code: str, version_no: int) -> str:
        """将组件编码和版本号转为 Release 中的逻辑模块路径。"""

        return ProjectArtifactBuilder.build_component_logical_path(component_code, version_no)

    @staticmethod
    def _collect_runtime_route_component_paths(runtime_route_config: dict[str, list[dict[str, object]]]) -> set[str]:
        """收集运行时路由配置中实际引用的页面组件别名路径。"""

        return ProjectArtifactBuilder.collect_runtime_route_component_paths(runtime_route_config)

    @staticmethod
    def _resolve_direct_entry_page(all_project_pages: list[Page], module_path: str) -> Page | None:
        """根据单页面预览入口解析目标页面；非页面模块入口时返回空。"""

        return ProjectArtifactBuilder.resolve_direct_entry_page(all_project_pages, module_path)

    @staticmethod
    def _normalize_direct_entry_module_path(module_path: str) -> str:
        """将单页面预览入口统一规范化为 `src/views/*.vue` 形式。"""

        return ProjectArtifactBuilder.normalize_direct_entry_module_path(module_path)

    @staticmethod
    def _merge_preview_root_pages(route_pages: list[Page], standalone_entry_page: Page | None) -> list[Page]:
        """合并路由页面与单页面预览入口，避免重复收集。"""

        return ProjectArtifactBuilder.merge_preview_root_pages(route_pages, standalone_entry_page)

    @staticmethod
    def _build_manifest_page_paths(route_pages: list[Page], standalone_entry_page: Page | None) -> set[str]:
        """生成页面模块白名单；单页面预览入口页始终不进入 manifest。"""

        return ProjectArtifactBuilder.build_manifest_page_paths(route_pages, standalone_entry_page)
