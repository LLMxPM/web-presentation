"""文件功能：解析并维护组件发布版本的资源参数索引。"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from typing import Literal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.asset import WorkspaceAsset
from app.models.workspace_component import WorkspaceComponent
from app.models.workspace_component_version import WorkspaceComponentVersion
from app.repositories.component_resource_index_repository import ComponentResourceIndexRepository
from app.repositories.module_dependency_repository import ModuleDependencyRepository
from app.services.font_normalization import collect_declared_font_asset_names
from app.services.resource_reference_parser import DYNAMIC_RESOURCE_NAME, ResourceReferenceParser


def build_component_version_missing_assets_warning(
    missing_asset_names: Sequence[str],
    *,
    mode: Literal["view", "preview"],
) -> str:
    """生成组件版本缺失工作空间资源的统一告警文案。"""

    joined = "、".join(missing_asset_names)
    if mode == "preview":
        return f"该历史版本引用的资源已从工作空间删除（{joined}），已自动降级忽略缺失资源进行预览；若恢复到草稿请替换或补齐后再发布。"
    return f"该版本引用的资源已从工作空间删除：{joined}。"


class ComponentResourceIndexService:
    """组件资源索引服务，负责发布版本资源引用的解析、写入与读取。"""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.repository = ComponentResourceIndexRepository(session)

    async def rebuild_component_version_index(
        self,
        *,
        component: WorkspaceComponent,
        component_version: WorkspaceComponentVersion,
    ) -> None:
        """按组件发布版本全量重建资源索引。"""

        resource_names = self.collect_version_resource_items(
            content=component_version.content,
            preview_schema=component_version.preview_schema,
        )
        await self.repository.replace_for_version(
            workspace_id=component.workspace_id,
            component_id=component.id,
            component_version_id=component_version.id,
            resource_names=resource_names,
        )

    async def list_resource_items_by_version(self, component_version_id: int):
        """读取指定组件版本的资源索引集合。"""

        return await self.repository.list_component_resources_by_version(component_version_id)

    async def list_missing_asset_names_for_version(
        self,
        *,
        workspace_id: int,
        component_version: WorkspaceComponentVersion,
        include_dependencies: bool = True,
    ) -> list[str]:
        """检查组件版本（及传递依赖的组件版本）引用但已不存在于工作空间的静态资源名。"""

        versions_by_id: dict[int, WorkspaceComponentVersion] = {int(component_version.id): component_version}
        if include_dependencies:
            dependency_repo = ModuleDependencyRepository(self.session)
            frontier: list[int] = [int(component_version.id)]
            visited: set[int] = {int(component_version.id)}
            while frontier:
                children_by_parent = await dependency_repo.list_component_version_dependency_version_ids_bulk(frontier)
                next_frontier: list[int] = []
                for child_ids in children_by_parent.values():
                    for child_id in child_ids:
                        if child_id not in visited:
                            visited.add(child_id)
                            next_frontier.append(child_id)
                frontier = next_frontier

            missing_version_ids = sorted(visited - set(versions_by_id.keys()))
            if missing_version_ids:
                dep_versions = (
                    await self.session.scalars(
                        select(WorkspaceComponentVersion).where(WorkspaceComponentVersion.id.in_(missing_version_ids))
                    )
                ).all()
                for dep_version in dep_versions:
                    versions_by_id[int(dep_version.id)] = dep_version

        referenced_names: set[str] = set()
        for version in versions_by_id.values():
            for _, resource_name in self.collect_version_resource_items(
                content=version.content,
                preview_schema=version.preview_schema,
            ):
                if resource_name and resource_name != DYNAMIC_RESOURCE_NAME:
                    referenced_names.add(resource_name)
            for font_name in self.collect_version_font_declarations(version.content):
                if font_name:
                    referenced_names.add(font_name)

        if not referenced_names:
            return []

        existing_names = {
            str(name)
            for name in (
                await self.session.scalars(
                    select(WorkspaceAsset.name)
                    .where(WorkspaceAsset.workspace_id == workspace_id)
                    .where(WorkspaceAsset.source_asset_id.is_(None))
                    .where(WorkspaceAsset.name.in_(sorted(referenced_names)))
                )
            ).all()
            if name
        }
        return sorted(referenced_names - existing_names)

    @staticmethod
    def collect_version_resource_items(
        *,
        content: str,
        preview_schema: str | None,
    ) -> set[tuple[str, str]]:
        """从组件源码和 preview_schema 中收集资源组件名与资源名。"""

        resource_items: set[tuple[str, str]] = set()
        _, template_resource_items = ResourceReferenceParser.collect_vue_component_index(content or "")
        resource_items.update(template_resource_items)

        for asset_name in ResourceReferenceParser.collect_static_asset_call_names([content or ""]):
            resource_items.add(("AssetHelper", asset_name))

        schema_result = ResourceReferenceParser.collect_preview_schema_asset_references(preview_schema)
        for asset_name in schema_result.asset_names:
            resource_items.add(("PreviewSchema", asset_name))
        if schema_result.has_dynamic:
            resource_items.add(("PreviewSchema", "__DYNAMIC__"))

        return resource_items

    @staticmethod
    def collect_version_font_declarations(content: str) -> list[str]:
        """从组件源码中提取 Runtime Kit 字体 API 显式声明的字体资源名。"""

        return collect_declared_font_asset_names([content or ""])

    @classmethod
    def version_references_asset(
        cls,
        *,
        content: str,
        preview_schema: str | None,
        asset_name: str,
        include_font_declarations: bool = False,
        indexed_resource_names: Iterable[str] | None = None,
    ) -> bool:
        """判断组件版本是否引用指定资源；当索引已存在时仍独立校验字体声明不被短路。"""

        if indexed_resource_names is not None:
            if asset_name in set(indexed_resource_names):
                return True
        else:
            resource_items = cls.collect_version_resource_items(
                content=content,
                preview_schema=preview_schema,
            )
            if any(resource_name == asset_name for _, resource_name in resource_items):
                return True
        return include_font_declarations and asset_name in cls.collect_version_font_declarations(content)
