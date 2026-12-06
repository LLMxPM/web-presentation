"""文件功能：封装组件版本资源参数索引的数据访问逻辑。"""

from __future__ import annotations

from collections.abc import Iterable

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.component_resource import ComponentVersionComponentResource


class ComponentResourceIndexRepository:
    """组件资源索引仓储，负责发布版本资源名集合的写入与查询。"""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def replace_for_version(
        self,
        *,
        workspace_id: int,
        component_id: int,
        component_version_id: int,
        resource_names: Iterable[tuple[str, str]],
    ) -> None:
        """按组件发布版本全量替换资源索引，确保重复执行幂等。"""

        await self.session.execute(
            delete(ComponentVersionComponentResource).where(
                ComponentVersionComponentResource.component_version_id == component_version_id
            )
        )

        resource_name_list = sorted(set(resource_names))
        if resource_name_list:
            self.session.add_all(
                [
                    ComponentVersionComponentResource(
                        workspace_id=workspace_id,
                        component_id=component_id,
                        component_version_id=component_version_id,
                        component_name=component_name,
                        resource_attr="name",
                        resource_name=resource_name,
                    )
                    for component_name, resource_name in resource_name_list
                ]
            )

        await self.session.flush()

    async def list_component_resources_by_version(
        self,
        component_version_id: int,
    ) -> list[ComponentVersionComponentResource]:
        """读取指定组件版本的资源索引集合。"""

        result = await self.session.scalars(
            select(ComponentVersionComponentResource)
            .where(ComponentVersionComponentResource.component_version_id == component_version_id)
            .order_by(
                ComponentVersionComponentResource.component_name.asc(),
                ComponentVersionComponentResource.resource_name.asc(),
            )
        )
        return list(result.all())

    async def list_component_version_ids_by_resource_name(self, workspace_id: int, resource_name: str) -> list[int]:
        """按工作空间和资源名反查引用该资源的组件版本 ID。"""

        result = await self.session.scalars(
            select(ComponentVersionComponentResource.component_version_id)
            .where(ComponentVersionComponentResource.workspace_id == workspace_id)
            .where(ComponentVersionComponentResource.resource_name == resource_name)
        )
        return list(dict.fromkeys(int(item) for item in result.all()))

    async def list_component_version_ids_by_resource_names(
        self,
        workspace_id: int,
        resource_names: Iterable[str],
    ) -> dict[str, set[int]]:
        """按工作空间和资源名集合批量反查引用该资源的组件版本 ID。"""

        normalized = sorted({str(name).strip() for name in resource_names if str(name or "").strip()})
        if not normalized:
            return {}
        rows = (
            await self.session.execute(
                select(
                    ComponentVersionComponentResource.resource_name,
                    ComponentVersionComponentResource.component_version_id,
                )
                .where(ComponentVersionComponentResource.workspace_id == workspace_id)
                .where(ComponentVersionComponentResource.resource_name.in_(normalized))
            )
        ).all()
        grouped: dict[str, set[int]] = {name: set() for name in normalized}
        for resource_name, component_version_id in rows:
            grouped.setdefault(str(resource_name), set()).add(int(component_version_id))
        return grouped

    async def list_component_resources_by_versions(
        self,
        component_version_ids: Iterable[int],
    ) -> dict[int, list[ComponentVersionComponentResource]]:
        """按组件版本集合批量读取资源索引，供闭包遍历按层批量查询。"""

        normalized = sorted({int(item) for item in component_version_ids})
        if not normalized:
            return {}
        rows = (
            await self.session.scalars(
                select(ComponentVersionComponentResource)
                .where(ComponentVersionComponentResource.component_version_id.in_(normalized))
                .order_by(
                    ComponentVersionComponentResource.component_name.asc(),
                    ComponentVersionComponentResource.resource_name.asc(),
                )
            )
        ).all()
        grouped: dict[int, list[ComponentVersionComponentResource]] = {item: [] for item in normalized}
        for row in rows:
            grouped[int(row.component_version_id)].append(row)
        return grouped
