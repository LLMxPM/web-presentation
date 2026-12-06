"""文件功能：统一提供资源引用预览、删除阻断校验与批量预检单一事实源。"""

from __future__ import annotations

import json
from collections.abc import Iterable, Sequence

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AppException
from app.models.asset import WorkspaceAsset
from app.models.component_resource import ComponentVersionComponentResource
from app.models.enums import AssetType, RecordStatus
from app.models.font import WorkspaceFontConfig
from app.models.page import Page
from app.models.page_component_dependency import PageVersionComponentDependency
from app.models.page_component_resource import PageVersionComponentResource
from app.models.page_version import PageVersion
from app.models.project_audio_cue import ProjectAudioCueBinding
from app.models.workspace import Project
from app.models.workspace_component import WorkspaceComponent
from app.models.workspace_component_version import WorkspaceComponentVersion
from app.models.workspace_theme import WorkspaceTheme
from app.repositories.component_resource_index_repository import ComponentResourceIndexRepository
from app.repositories.module_dependency_repository import (
    DEPENDENCY_KIND_COMPONENT,
    ModuleDependencyRepository,
)
from app.schemas.asset import AssetDeleteBlockingReason, AssetReferenceSummary
from app.schemas.project import normalize_project_build_extra_assets_config
from app.services.asset_binding_service import AssetBindingService
from app.services.component_dependency_service import ComponentDependencyService
from app.services.component_resource_index_service import ComponentResourceIndexService
from app.services.font_normalization import collect_declared_font_asset_names


def _build_name_search_tokens(asset_names: Iterable[str]) -> list[str]:
    """构造资源名粗筛子串，兼容原始文本与 preview_schema 中的 JSON 转义。"""

    tokens: set[str] = set()
    for name in asset_names:
        if not name:
            continue
        tokens.add(name)
        escaped = json.dumps(name)[1:-1]
        if escaped and escaped != name:
            tokens.add(escaped)
    return sorted(tokens)


def _has_font_declaration_marker(source: str | None) -> bool:
    """快速判断源码文本是否可能包含 Runtime Kit 字体声明调用。"""

    text = source or ""
    return "useAssetFontFamily" in text or "resolveAssetFontFamily" in text


class AssetReferenceService:
    """资源引用与删除阻断校验单一事实源，统一单查、预览、单删与批删口径。"""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def preview_asset_references(self, workspace_id: int, asset_id: int) -> AssetReferenceSummary:
        """按工作空间与资源 ID 查询完整引用明细及可删除判定。"""

        asset = await self._get_asset_or_raise(workspace_id, asset_id)
        return await self.get_blocking_references(workspace_id, asset)

    async def get_blocking_references(
        self,
        workspace_id: int,
        asset: WorkspaceAsset,
        *,
        history_assets: Sequence[WorkspaceAsset] | None = None,
    ) -> AssetReferenceSummary:
        """查询单个资源的全部有效引用、运行态占用与阻断原因。"""

        history_ids_by_asset: dict[int, list[int]] | None = None
        if history_assets is not None:
            history_ids_by_asset = {int(asset.id): [int(item.id) for item in history_assets]}
        summaries = await self._collect_summaries_for_assets(
            workspace_id,
            [asset],
            history_ids_by_asset=history_ids_by_asset,
        )
        return summaries[int(asset.id)]

    async def get_blocking_references_batch(
        self,
        workspace_id: int,
        assets: Sequence[WorkspaceAsset],
    ) -> dict[int, AssetReferenceSummary]:
        """批量查询多个资源的有效引用、运行态占用与阻断原因，避免 N+1 查询。"""

        return await self._collect_summaries_for_assets(workspace_id, assets)

    @staticmethod
    def format_blocking_summary_message(blocking_reasons: Sequence[AssetDeleteBlockingReason]) -> str:
        """把结构化阻断原因列表格式化为统一的 409 / 批删提示文案。"""

        if not blocking_reasons:
            return "资源仍存在引用，请先解除引用后再删除。"
        joined = "、".join(reason.message for reason in blocking_reasons if reason.message)
        return f"资源无法删除：{joined}。" if joined else "资源仍存在引用，请先解除引用后再删除。"

    async def _get_asset_or_raise(self, workspace_id: int, asset_id: int) -> WorkspaceAsset:
        """读取工作空间内指定资源，不存在时抛出统一 404。"""

        asset = await self.session.scalar(
            select(WorkspaceAsset)
            .where(WorkspaceAsset.workspace_id == workspace_id)
            .where(WorkspaceAsset.id == asset_id)
        )
        if asset is None:
            raise AppException(status_code=404, code="ASSET_NOT_FOUND", detail="未找到目标静态资源。")
        return asset

    async def _collect_summaries_for_assets(
        self,
        workspace_id: int,
        assets: Sequence[WorkspaceAsset],
        *,
        history_ids_by_asset: dict[int, list[int]] | None = None,
    ) -> dict[int, AssetReferenceSummary]:
        """统一执行 8 类引用及运行态绑定的批量收集与聚合。"""

        asset_list = list(assets)
        if not asset_list:
            return {}

        asset_by_id = {int(item.id): item for item in asset_list}
        resolved_history_ids = (
            history_ids_by_asset
            if history_ids_by_asset is not None
            else await self._load_history_ids_by_asset(workspace_id, list(asset_by_id.keys()))
        )

        # 建立「主资源或任意历史副本 ID -> 目标资源 ID」反查表，确保运行态持有与外键引用归属一致。
        family_id_to_target_ids: dict[int, set[int]] = {}
        all_family_ids: list[int] = []
        for asset in asset_list:
            target_id = int(asset.id)
            family_ids = [target_id, *resolved_history_ids.get(target_id, [])]
            for family_id in family_ids:
                if family_id not in family_id_to_target_ids:
                    all_family_ids.append(family_id)
                family_id_to_target_ids.setdefault(family_id, set()).add(target_id)

        target_ids_by_name: dict[str, set[int]] = {}
        font_names: set[str] = set()
        for asset in asset_list:
            target_ids_by_name.setdefault(str(asset.name), set()).add(int(asset.id))
            if asset.asset_type == AssetType.FONT.value:
                font_names.add(str(asset.name))

        buckets: dict[int, dict[str, list[dict[str, object]]]] = {
            asset_id: {
                "theme": [],
                "font": [],
                "page": [],
                "component": [],
                "component_version": [],
                "project_audio_cue": [],
                "project_build_extra_asset": [],
                "active_binding": [],
            }
            for asset_id in asset_by_id
        }

        await self._collect_theme_references(
            workspace_id=workspace_id,
            all_family_ids=all_family_ids,
            family_id_to_target_ids=family_id_to_target_ids,
            target_ids_by_name=target_ids_by_name,
            buckets=buckets,
        )
        await self._collect_font_references(
            workspace_id=workspace_id,
            all_family_ids=all_family_ids,
            family_id_to_target_ids=family_id_to_target_ids,
            target_ids_by_name=target_ids_by_name,
            buckets=buckets,
        )
        await self._collect_page_references(
            workspace_id=workspace_id,
            target_ids_by_name=target_ids_by_name,
            font_names=font_names,
            buckets=buckets,
        )
        await self._collect_component_draft_references(
            workspace_id=workspace_id,
            target_ids_by_name=target_ids_by_name,
            font_names=font_names,
            buckets=buckets,
        )
        await self._collect_component_version_references(
            workspace_id=workspace_id,
            target_ids_by_name=target_ids_by_name,
            font_names=font_names,
            buckets=buckets,
        )
        await self._collect_project_audio_cue_references(
            all_family_ids=all_family_ids,
            family_id_to_target_ids=family_id_to_target_ids,
            buckets=buckets,
        )
        await self._collect_project_build_extra_asset_references(
            workspace_id=workspace_id,
            target_ids_by_name=target_ids_by_name,
            buckets=buckets,
        )
        await self._collect_active_binding_references(
            all_family_ids=all_family_ids,
            family_id_to_target_ids=family_id_to_target_ids,
            buckets=buckets,
        )

        return {
            asset_id: self._build_summary(asset_by_id[asset_id], buckets[asset_id])
            for asset_id in asset_by_id
        }

    async def _load_history_ids_by_asset(
        self,
        workspace_id: int,
        asset_ids: list[int],
    ) -> dict[int, list[int]]:
        """批量读取目标资源关联的历史归档副本 ID，供运行态与外键检查汇总。"""

        if not asset_ids:
            return {}
        rows = (
            await self.session.execute(
                select(WorkspaceAsset.source_asset_id, WorkspaceAsset.id)
                .where(WorkspaceAsset.workspace_id == workspace_id)
                .where(WorkspaceAsset.source_asset_id.in_(asset_ids))
            )
        ).all()
        grouped: dict[int, list[int]] = {asset_id: [] for asset_id in asset_ids}
        for source_asset_id, history_id in rows:
            if source_asset_id is not None:
                grouped.setdefault(int(source_asset_id), []).append(int(history_id))
        return grouped

    async def _collect_theme_references(
        self,
        *,
        workspace_id: int,
        all_family_ids: list[int],
        family_id_to_target_ids: dict[int, set[int]],
        target_ids_by_name: dict[str, set[int]],
        buckets: dict[int, dict[str, list[dict[str, object]]]],
    ) -> None:
        """收集未软删除主题对资源的 ID 与路径/图标名引用。"""

        asset_names = list(target_ids_by_name.keys())
        conditions = []
        if all_family_ids:
            conditions.extend(
                [
                    WorkspaceTheme.logo_asset_id.in_(all_family_ids),
                    WorkspaceTheme.invert_logo_asset_id.in_(all_family_ids),
                    WorkspaceTheme.project_icon_asset_id.in_(all_family_ids),
                ]
            )
        if asset_names:
            conditions.extend(
                [
                    WorkspaceTheme.logo_path.in_(asset_names),
                    WorkspaceTheme.invert_logo_path.in_(asset_names),
                    WorkspaceTheme.project_icon_name.in_(asset_names),
                ]
            )
        if not conditions:
            return

        themes = (
            await self.session.execute(
                select(WorkspaceTheme)
                .where(WorkspaceTheme.workspace_id == workspace_id)
                .where(WorkspaceTheme.deleted_at.is_(None))
                .where(or_(*conditions))
                .order_by(WorkspaceTheme.id.asc())
            )
        ).scalars().all()

        seen_pairs: set[tuple[int, int]] = set()
        for theme in themes:
            matched_targets: set[int] = set()
            for ref_id in (theme.logo_asset_id, theme.invert_logo_asset_id, theme.project_icon_asset_id):
                if ref_id is not None:
                    matched_targets.update(family_id_to_target_ids.get(int(ref_id), ()))
            for ref_name in (theme.logo_path, theme.invert_logo_path, theme.project_icon_name):
                if ref_name:
                    matched_targets.update(target_ids_by_name.get(str(ref_name), ()))
            for target_id in sorted(matched_targets):
                pair = (target_id, int(theme.id))
                if pair in seen_pairs:
                    continue
                seen_pairs.add(pair)
                buckets[target_id]["theme"].append(
                    {"kind": "theme", "id": int(theme.id), "name": theme.name}
                )

    async def _collect_font_references(
        self,
        *,
        workspace_id: int,
        all_family_ids: list[int],
        family_id_to_target_ids: dict[int, set[int]],
        target_ids_by_name: dict[str, set[int]],
        buckets: dict[int, dict[str, list[dict[str, object]]]],
    ) -> None:
        """收集字体注册配置表对资源的引用。"""

        asset_names = list(target_ids_by_name.keys())
        conditions = []
        if all_family_ids:
            conditions.append(WorkspaceFontConfig.asset_id.in_(all_family_ids))
        if asset_names:
            conditions.append(WorkspaceFontConfig.asset_name.in_(asset_names))
        if not conditions:
            return

        font_configs = (
            await self.session.execute(
                select(WorkspaceFontConfig)
                .where(WorkspaceFontConfig.workspace_id == workspace_id)
                .where(or_(*conditions))
                .order_by(WorkspaceFontConfig.id.asc())
            )
        ).scalars().all()

        seen_pairs: set[tuple[int, int]] = set()
        for font_config in font_configs:
            matched_targets = set(family_id_to_target_ids.get(int(font_config.asset_id), ()))
            matched_targets.update(target_ids_by_name.get(str(font_config.asset_name), ()))
            for target_id in sorted(matched_targets):
                pair = (target_id, int(font_config.id))
                if pair in seen_pairs:
                    continue
                seen_pairs.add(pair)
                buckets[target_id]["font"].append(
                    {"kind": "font", "id": int(font_config.id), "name": font_config.asset_name}
                )

    async def _collect_page_references(
        self,
        *,
        workspace_id: int,
        target_ids_by_name: dict[str, set[int]],
        font_names: set[str],
        buckets: dict[int, dict[str, list[dict[str, object]]]],
    ) -> None:
        """收集有效页面（含归档页、排除软删项目下孤儿页）当前版本的索引与字体声明引用。"""

        asset_names = list(target_ids_by_name.keys())
        if not asset_names:
            return

        seen_pairs: set[tuple[int, int]] = set()

        indexed_rows = (
            await self.session.execute(
                select(
                    Page.id,
                    Page.title,
                    Page.status,
                    Page.project_id,
                    Project.name,
                    PageVersionComponentResource.resource_name,
                )
                .join(PageVersion, PageVersion.page_id == Page.id)
                .join(PageVersionComponentResource, PageVersionComponentResource.page_version_id == PageVersion.id)
                .outerjoin(Project, Page.project_id == Project.id)
                .where(Page.workspace_id == workspace_id)
                .where(Page.deleted_at.is_(None))
                .where(or_(Page.project_id.is_(None), Project.deleted_at.is_(None)))
                .where(PageVersion.version_no == Page.current_version_no)
                .where(PageVersionComponentResource.resource_name.in_(asset_names))
                .order_by(Page.id.asc())
            )
        ).all()

        for page_id, page_title, page_status, project_id, project_name, resource_name in indexed_rows:
            for target_id in sorted(target_ids_by_name.get(str(resource_name), ())):
                pair = (target_id, int(page_id))
                if pair in seen_pairs:
                    continue
                seen_pairs.add(pair)
                buckets[target_id]["page"].append(
                    self._build_page_reference_item(
                        page_id=int(page_id),
                        page_title=str(page_title),
                        page_status=str(getattr(page_status, "value", page_status)),
                        project_id=int(project_id) if project_id is not None else None,
                        project_name=str(project_name) if project_name is not None else None,
                    )
                )

        if not font_names:
            return

        page_rows = (
            await self.session.execute(
                select(
                    Page.id,
                    Page.title,
                    Page.status,
                    Page.project_id,
                    Project.name,
                    Page.page_content,
                    PageVersion.content,
                )
                .join(PageVersion, PageVersion.page_id == Page.id)
                .outerjoin(Project, Page.project_id == Project.id)
                .where(Page.workspace_id == workspace_id)
                .where(Page.deleted_at.is_(None))
                .where(or_(Page.project_id.is_(None), Project.deleted_at.is_(None)))
                .where(PageVersion.version_no == Page.current_version_no)
                .order_by(Page.id.asc())
            )
        ).all()

        for page_id, page_title, page_status, project_id, project_name, page_content, version_content in page_rows:
            if not (_has_font_declaration_marker(page_content) or _has_font_declaration_marker(version_content)):
                continue
            declared = set(collect_declared_font_asset_names([page_content or "", version_content or ""]))
            for matched_font in sorted(declared & font_names):
                for target_id in sorted(target_ids_by_name.get(matched_font, ())):
                    pair = (target_id, int(page_id))
                    if pair in seen_pairs:
                        continue
                    seen_pairs.add(pair)
                    buckets[target_id]["page"].append(
                        self._build_page_reference_item(
                            page_id=int(page_id),
                            page_title=str(page_title),
                            page_status=str(getattr(page_status, "value", page_status)),
                            project_id=int(project_id) if project_id is not None else None,
                            project_name=str(project_name) if project_name is not None else None,
                        )
                    )

    @staticmethod
    def _build_page_reference_item(
        *,
        page_id: int,
        page_title: str,
        page_status: str,
        project_id: int | None,
        project_name: str | None,
    ) -> dict[str, object]:
        """构造包含所属项目与归档状态的页面引用明细。"""

        return {
            "kind": "page",
            "id": page_id,
            "name": page_title,
            "project_id": project_id,
            "project_name": project_name,
            "page_status": page_status,
        }

    async def _collect_component_draft_references(
        self,
        *,
        workspace_id: int,
        target_ids_by_name: dict[str, set[int]],
        font_names: set[str],
        buckets: dict[int, dict[str, list[dict[str, object]]]],
    ) -> None:
        """收集活跃组件草稿源码与 preview_schema 中的静态资源及字体声明引用。"""

        asset_names = set(target_ids_by_name.keys())
        if not asset_names:
            return

        search_tokens = _build_name_search_tokens(asset_names)
        stmt = (
            select(WorkspaceComponent)
            .where(WorkspaceComponent.workspace_id == workspace_id)
            .where(WorkspaceComponent.status == RecordStatus.ACTIVE.value)
            .where(WorkspaceComponent.deleted_at.is_(None))
            .order_by(WorkspaceComponent.id.asc())
        )
        # 少量资源走 SQL 子串粗筛；大批量删除时一次读取后在内存筛选，避免超长 OR 表达式。
        use_sql_prefilter = 0 < len(search_tokens) <= 40
        if use_sql_prefilter:
            prefilter_clauses = []
            for token in search_tokens:
                prefilter_clauses.append(WorkspaceComponent.content.contains(token, autoescape=True))
                prefilter_clauses.append(WorkspaceComponent.preview_schema.contains(token, autoescape=True))
            if font_names:
                prefilter_clauses.append(WorkspaceComponent.content.contains("useAssetFontFamily", autoescape=True))
                prefilter_clauses.append(WorkspaceComponent.content.contains("resolveAssetFontFamily", autoescape=True))
            stmt = stmt.where(or_(*prefilter_clauses))

        components = (await self.session.execute(stmt)).scalars().all()
        seen_pairs: set[tuple[int, int]] = set()
        for component in components:
            content_text = component.content or ""
            schema_text = component.preview_schema or ""
            if not use_sql_prefilter:
                has_token = any(token in content_text or token in schema_text for token in search_tokens)
                has_font_call = bool(font_names) and _has_font_declaration_marker(content_text)
                if not (has_token or has_font_call):
                    continue

            referenced_names = {
                resource_name
                for _, resource_name in ComponentResourceIndexService.collect_version_resource_items(
                    content=content_text,
                    preview_schema=component.preview_schema,
                )
            }
            if font_names and _has_font_declaration_marker(content_text):
                referenced_names.update(ComponentResourceIndexService.collect_version_font_declarations(content_text))

            for matched_name in sorted(referenced_names & asset_names):
                for target_id in sorted(target_ids_by_name.get(matched_name, ())):
                    pair = (target_id, int(component.id))
                    if pair in seen_pairs:
                        continue
                    seen_pairs.add(pair)
                    buckets[target_id]["component"].append(
                        {"kind": "component", "id": int(component.id), "name": component.name}
                    )

    async def _collect_component_version_references(
        self,
        *,
        workspace_id: int,
        target_ids_by_name: dict[str, set[int]],
        font_names: set[str],
        buckets: dict[int, dict[str, list[dict[str, object]]]],
    ) -> None:
        """收集受保护组件发布版本（活跃当前版及有效页面/活跃草稿/当前版依赖闭包）的资源与字体引用。"""

        asset_names = set(target_ids_by_name.keys())
        if not asset_names:
            return

        protected_version_ids_set = await self._load_protected_component_version_ids(workspace_id)
        if not protected_version_ids_set:
            return
        protected_rows = (
            await self.session.execute(
                select(WorkspaceComponentVersion, WorkspaceComponent)
                .join(WorkspaceComponent, WorkspaceComponent.id == WorkspaceComponentVersion.component_id)
                .where(WorkspaceComponent.workspace_id == workspace_id)
                .where(WorkspaceComponent.deleted_at.is_(None))
                .where(WorkspaceComponentVersion.id.in_(sorted(protected_version_ids_set)))
                .order_by(WorkspaceComponent.id.asc(), WorkspaceComponentVersion.version_no.asc())
            )
        ).all()
        if not protected_rows:
            return

        protected_by_version_id: dict[int, tuple[WorkspaceComponentVersion, WorkspaceComponent]] = {
            int(version.id): (version, component)
            for version, component in protected_rows
        }
        protected_version_ids = list(protected_by_version_id.keys())

        # 路径 A：批量索引反查，避免逐版本查询产生 N+1。
        indexed_hits_by_name = await ComponentResourceIndexRepository(
            self.session
        ).list_component_version_ids_by_resource_names(workspace_id, asset_names)

        seen_pairs: set[tuple[int, int]] = set()
        for resource_name, version_ids in indexed_hits_by_name.items():
            for version_id in sorted(version_ids):
                pair_row = protected_by_version_id.get(version_id)
                if pair_row is None:
                    continue
                version, component = pair_row
                self._append_component_version_match(
                    target_ids=target_ids_by_name.get(resource_name, ()),
                    version=version,
                    component=component,
                    seen_pairs=seen_pairs,
                    buckets=buckets,
                )

        # 路径 B：仅对索引表为空的历史遗留版本兜底解析。
        indexed_version_ids = set(
            (
                await self.session.scalars(
                    select(ComponentVersionComponentResource.component_version_id)
                    .where(ComponentVersionComponentResource.component_version_id.in_(protected_version_ids))
                    .distinct()
                )
            ).all()
        )
        for version_id in protected_version_ids:
            if version_id in indexed_version_ids:
                continue
            version, component = protected_by_version_id[version_id]
            parsed_names = {
                resource_name
                for _, resource_name in ComponentResourceIndexService.collect_version_resource_items(
                    content=version.content,
                    preview_schema=version.preview_schema,
                )
            }
            for matched_name in sorted(parsed_names & asset_names):
                self._append_component_version_match(
                    target_ids=target_ids_by_name.get(matched_name, ()),
                    version=version,
                    component=component,
                    seen_pairs=seen_pairs,
                    buckets=buckets,
                )

        # 路径 C：字体声明独立检查，确保索引非空时不短路字体引用校验。
        if font_names:
            for version_id in protected_version_ids:
                version, component = protected_by_version_id[version_id]
                if not _has_font_declaration_marker(version.content):
                    continue
                declared_fonts = set(ComponentResourceIndexService.collect_version_font_declarations(version.content))
                for matched_font in sorted(declared_fonts & font_names):
                    self._append_component_version_match(
                        target_ids=target_ids_by_name.get(matched_font, ()),
                        version=version,
                        component=component,
                        seen_pairs=seen_pairs,
                        buckets=buckets,
                    )

    @staticmethod
    def _append_component_version_match(
        *,
        target_ids: Iterable[int],
        version: WorkspaceComponentVersion,
        component: WorkspaceComponent,
        seen_pairs: set[tuple[int, int]],
        buckets: dict[int, dict[str, list[dict[str, object]]]],
    ) -> None:
        """按目标资产与组件版本去重写入组件版本引用明细。"""

        for target_id in sorted(target_ids):
            pair = (target_id, int(version.id))
            if pair in seen_pairs:
                continue
            seen_pairs.add(pair)
            buckets[target_id]["component_version"].append(
                {
                    "kind": "component_version",
                    "id": int(version.id),
                    "component_id": int(component.id),
                    "name": component.name,
                    "version_no": int(version.version_no),
                }
            )

    async def _load_protected_component_version_ids(self, workspace_id: int) -> set[int]:
        """计算受保护的组件发布版本闭包：活跃组件当前版本 ∪ 有效页面/活跃草稿/发布版本依赖闭包。"""

        # 起点 1：活跃组件当前最新发布版本（未引用的历史旧版本不再自动锁死资源）。
        active_current_ids = {
            int(item)
            for item in (
                await self.session.scalars(
                    select(WorkspaceComponentVersion.id)
                    .join(WorkspaceComponent, WorkspaceComponent.id == WorkspaceComponentVersion.component_id)
                    .where(WorkspaceComponent.workspace_id == workspace_id)
                    .where(WorkspaceComponent.deleted_at.is_(None))
                    .where(WorkspaceComponent.status == RecordStatus.ACTIVE.value)
                    .where(WorkspaceComponent.current_version_no > 0)
                    .where(WorkspaceComponentVersion.version_no == WorkspaceComponent.current_version_no)
                )
            ).all()
            if item is not None
        }

        # 起点 2：有效页面（含归档页、排除软删项目下孤儿页）当前版本直接引用的组件版本。
        effective_page_direct_ids = {
            int(item)
            for item in (
                await self.session.scalars(
                    select(PageVersionComponentDependency.component_version_id)
                    .join(PageVersion, PageVersion.id == PageVersionComponentDependency.page_version_id)
                    .join(Page, Page.id == PageVersion.page_id)
                    .outerjoin(Project, Page.project_id == Project.id)
                    .where(Page.workspace_id == workspace_id)
                    .where(Page.deleted_at.is_(None))
                    .where(or_(Page.project_id.is_(None), Project.deleted_at.is_(None)))
                    .where(PageVersion.version_no == Page.current_version_no)
                    .where(PageVersionComponentDependency.dependency_kind == DEPENDENCY_KIND_COMPONENT)
                    .where(PageVersionComponentDependency.component_version_id.is_not(None))
                )
            ).all()
            if item is not None
        }

        # 起点 3：活跃组件草稿直接引用的固定组件版本（草稿依赖不落索引表，需实时提取）。
        active_draft_direct_ids = await self._load_active_component_draft_dependency_version_ids(workspace_id)

        seed_ids = active_current_ids | effective_page_direct_ids | active_draft_direct_ids
        if not seed_ids:
            return set()

        dependency_repository = ModuleDependencyRepository(self.session)
        visited: set[int] = set(seed_ids)
        frontier: list[int] = sorted(seed_ids)
        while frontier:
            children_by_parent = await dependency_repository.list_component_version_dependency_version_ids_bulk(frontier)
            next_frontier: list[int] = []
            for child_ids in children_by_parent.values():
                for child_id in child_ids:
                    if child_id not in visited:
                        visited.add(child_id)
                        next_frontier.append(child_id)
            frontier = next_frontier
        return visited

    async def _load_active_component_draft_dependency_version_ids(self, workspace_id: int) -> set[int]:
        """提取活跃组件草稿源码中静态引用的组件发布版本 ID（忽略非法语法避免阻断引用检查）。"""

        draft_rows = (
            await self.session.execute(
                select(WorkspaceComponent.code, WorkspaceComponent.content)
                .where(WorkspaceComponent.workspace_id == workspace_id)
                .where(WorkspaceComponent.deleted_at.is_(None))
                .where(WorkspaceComponent.status == RecordStatus.ACTIVE.value)
                .where(WorkspaceComponent.content.contains("workspace-components", autoescape=True))
            )
        ).all()
        if not draft_rows:
            return set()

        draft_refs: set[tuple[str, int]] = set()
        for component_code, content in draft_rows:
            extracted = ComponentDependencyService.extract_workspace_component_refs(
                content or "",
                importer_module_path=f"src/workspace-components/{component_code}/draft.vue",
            )
            draft_refs.update(extracted)
        if not draft_refs:
            return set()

        target_codes = sorted({code for code, _ in draft_refs})
        version_rows = (
            await self.session.execute(
                select(
                    WorkspaceComponent.code,
                    WorkspaceComponentVersion.version_no,
                    WorkspaceComponentVersion.id,
                )
                .join(WorkspaceComponent, WorkspaceComponent.id == WorkspaceComponentVersion.component_id)
                .where(WorkspaceComponent.workspace_id == workspace_id)
                .where(WorkspaceComponent.deleted_at.is_(None))
                .where(WorkspaceComponent.code.in_(target_codes))
            )
        ).all()
        return {
            int(version_id)
            for code, version_no, version_id in version_rows
            if (str(code), int(version_no)) in draft_refs
        }

    async def _collect_project_audio_cue_references(
        self,
        *,
        all_family_ids: list[int],
        family_id_to_target_ids: dict[int, set[int]],
        buckets: dict[int, dict[str, list[dict[str, object]]]],
    ) -> None:
        """收集未软删除项目上的音频 cue 绑定，归档项目保留阻断。"""

        if not all_family_ids:
            return
        rows = (
            await self.session.execute(
                select(Project, ProjectAudioCueBinding.cue_key, ProjectAudioCueBinding.asset_id)
                .join(ProjectAudioCueBinding, ProjectAudioCueBinding.project_id == Project.id)
                .where(ProjectAudioCueBinding.asset_id.in_(all_family_ids))
                .where(Project.deleted_at.is_(None))
                .order_by(Project.id.asc(), ProjectAudioCueBinding.cue_key.asc())
            )
        ).all()

        seen_keys: set[tuple[int, int, str]] = set()
        for project, cue_key, bound_asset_id in rows:
            for target_id in sorted(family_id_to_target_ids.get(int(bound_asset_id), ())):
                dedup_key = (target_id, int(project.id), str(cue_key))
                if dedup_key in seen_keys:
                    continue
                seen_keys.add(dedup_key)
                buckets[target_id]["project_audio_cue"].append(
                    {
                        "kind": "project_audio_cue",
                        "id": int(project.id),
                        "project_id": int(project.id),
                        "project_name": project.name,
                        "name": project.name,
                        "cue_key": str(cue_key),
                    }
                )

    async def _collect_project_build_extra_asset_references(
        self,
        *,
        workspace_id: int,
        target_ids_by_name: dict[str, set[int]],
        buckets: dict[int, dict[str, list[dict[str, object]]]],
    ) -> None:
        """收集未软删除项目 build_extra_assets_json 配置中声明的额外构建资源引用。"""

        asset_names = set(target_ids_by_name.keys())
        if not asset_names:
            return

        projects = (
            await self.session.execute(
                select(Project)
                .where(Project.workspace_id == workspace_id)
                .where(Project.deleted_at.is_(None))
                .where(Project.build_extra_assets_json.is_not(None))
                .order_by(Project.id.asc())
            )
        ).scalars().all()

        seen_pairs: set[tuple[int, int]] = set()
        for project in projects:
            extra_names = set(normalize_project_build_extra_assets_config(project.build_extra_assets_json).asset_names)
            for matched_name in sorted(extra_names & asset_names):
                for target_id in sorted(target_ids_by_name.get(matched_name, ())):
                    pair = (target_id, int(project.id))
                    if pair in seen_pairs:
                        continue
                    seen_pairs.add(pair)
                    buckets[target_id]["project_build_extra_asset"].append(
                        {
                            "kind": "project_build_extra_asset",
                            "id": int(project.id),
                            "project_id": int(project.id),
                            "project_name": project.name,
                            "name": project.name,
                        }
                    )

    async def _collect_active_binding_references(
        self,
        *,
        all_family_ids: list[int],
        family_id_to_target_ids: dict[int, set[int]],
        buckets: dict[int, dict[str, list[dict[str, object]]]],
    ) -> None:
        """收集尚未过期的运行态资源占用绑定，使预览与硬删除阻断口径完全一致。"""

        if not all_family_ids:
            return
        bindings = await AssetBindingService(self.session).list_active_bindings_for_assets(all_family_ids)
        seen_pairs: set[tuple[int, int]] = set()
        for binding in bindings:
            for target_id in sorted(family_id_to_target_ids.get(int(binding.asset_id), ())):
                pair = (target_id, int(binding.id))
                if pair in seen_pairs:
                    continue
                seen_pairs.add(pair)
                buckets[target_id]["active_binding"].append(
                    {
                        "kind": "active_binding",
                        "id": int(binding.id),
                        "name": f"{binding.owner_kind}:{binding.owner_key}",
                        "owner_kind": binding.owner_kind,
                        "owner_key": binding.owner_key,
                        "expires_at": binding.expires_at.isoformat() if binding.expires_at else None,
                    }
                )

    @staticmethod
    def _build_summary(
        asset: WorkspaceAsset,
        bucket: dict[str, list[dict[str, object]]],
    ) -> AssetReferenceSummary:
        """组装单个资源的计数、明细列表以及严格对齐删除逻辑的 blocking_reasons。"""

        themes = bucket["theme"]
        fonts = bucket["font"]
        pages = bucket["page"]
        components = bucket["component"]
        component_versions = bucket["component_version"]
        project_cues = bucket["project_audio_cue"]
        project_build_extras = bucket["project_build_extra_asset"]
        active_bindings = bucket["active_binding"]

        references = [
            *themes,
            *fonts,
            *pages,
            *components,
            *component_versions,
            *project_cues,
            *project_build_extras,
            *active_bindings,
        ]

        blocking_reasons: list[AssetDeleteBlockingReason] = []
        status_value = str(getattr(asset.status, "value", asset.status))
        if status_value != RecordStatus.ARCHIVED.value:
            blocking_reasons.append(
                AssetDeleteBlockingReason(
                    code="ASSET_DELETE_REQUIRES_ARCHIVE",
                    kind="status",
                    count=1,
                    message="资源尚未归档，仅允许删除已归档资源",
                )
            )
        reason_specs = [
            ("ASSET_REFERENCED_BY_THEME", "theme", len(themes), lambda count: f"被 {count} 个主题引用"),
            ("ASSET_REFERENCED_BY_FONT", "font", len(fonts), lambda count: f"存在 {count} 条字体配置"),
            ("ASSET_REFERENCED_BY_PAGE", "page", len(pages), lambda count: f"被 {count} 个页面引用"),
            ("ASSET_REFERENCED_BY_COMPONENT", "component", len(components), lambda count: f"被 {count} 个组件草稿引用"),
            (
                "ASSET_REFERENCED_BY_COMPONENT_VERSION",
                "component_version",
                len(component_versions),
                lambda count: f"被 {count} 个组件版本引用",
            ),
            (
                "ASSET_REFERENCED_BY_PROJECT_AUDIO_CUE",
                "project_audio_cue",
                len(project_cues),
                lambda count: f"被 {count} 个项目音效绑定引用",
            ),
            (
                "ASSET_REFERENCED_BY_PROJECT_BUILD_EXTRA_ASSET",
                "project_build_extra_asset",
                len(project_build_extras),
                lambda count: f"被 {count} 个项目构建额外资源配置引用",
            ),
            (
                "ASSET_HELD_BY_ACTIVE_BINDING",
                "active_binding",
                len(active_bindings),
                lambda count: f"被 {count} 个在途任务或有效预览快照占用",
            ),
        ]
        for code, kind, count, message_builder in reason_specs:
            if count > 0:
                blocking_reasons.append(
                    AssetDeleteBlockingReason(
                        code=code,
                        kind=kind,
                        count=count,
                        message=message_builder(count),
                    )
                )

        return AssetReferenceSummary(
            theme_count=len(themes),
            font_count=len(fonts),
            page_count=len(pages),
            component_count=len(components),
            component_version_count=len(component_versions),
            project_audio_cue_count=len(project_cues),
            project_build_extra_asset_count=len(project_build_extras),
            active_binding_count=len(active_bindings),
            blocking_reasons=blocking_reasons,
            references=references,
        )
