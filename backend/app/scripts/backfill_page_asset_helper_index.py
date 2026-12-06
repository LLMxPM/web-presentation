"""文件功能：为存量受保护页面当前版本回填静态资源 helper（AssetHelper）组件资源索引。

扫描范围覆盖工作空间内全部未软删除页面（包含已归档页面，排除已软删除项目下孤儿页），
支持 --dry-run 预览与严格幂等重跑。
"""

from __future__ import annotations

import argparse
import asyncio
import json
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_session_factory
from app.models.enums import PageFileType, RecordStatus
from app.models.page import Page
from app.models.page_component_usage import PageVersionComponentUsage
from app.models.page_version import PageVersion
from app.models.workspace import Project
from app.repositories.page_component_index_repository import PageComponentIndexRepository
from app.scripts.diagnose_ai_run import load_backend_env_for_cli
from app.services.page_component_index_service import PageComponentIndexService


async def backfill_page_asset_helper_index(
    session: AsyncSession,
    *,
    workspace_id: int | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    """扫描全部受保护 Vue 页面的当前版本，幂等补齐 AssetHelper 与组件资源索引。"""

    stmt = (
        select(Page, PageVersion)
        .join(PageVersion, PageVersion.page_id == Page.id)
        .outerjoin(Project, Page.project_id == Project.id)
        .where(Page.deleted_at.is_(None))
        .where(or_(Page.project_id.is_(None), Project.deleted_at.is_(None)))
        .where(PageVersion.version_no == Page.current_version_no)
        .where(Page.file_type == PageFileType.VUE.value)
        .order_by(Page.id.asc())
    )
    if workspace_id is not None:
        stmt = stmt.where(Page.workspace_id == workspace_id)

    rows = list((await session.execute(stmt)).all())
    version_ids = [int(page_version.id) for _, page_version in rows]

    index_repository = PageComponentIndexRepository(session)
    existing_resources_by_version = await index_repository.list_component_resources_by_versions(version_ids)
    existing_usages_by_version = await _load_component_usages_by_versions(session, version_ids)

    index_service = PageComponentIndexService(session)
    archived_page_count = 0
    updated_page_ids: list[int] = []
    unchanged_count = 0

    for page, page_version in rows:
        status_value = str(getattr(page.status, "value", page.status))
        if status_value == RecordStatus.ARCHIVED.value:
            archived_page_count += 1

        expected_components, expected_resources = index_service._collect_component_index(page_version.content or "")
        current_components = existing_usages_by_version.get(int(page_version.id), set())
        current_resources = {
            (str(item.component_name), str(item.resource_name))
            for item in existing_resources_by_version.get(int(page_version.id), [])
        }
        if current_components == expected_components and current_resources == expected_resources:
            unchanged_count += 1
            continue

        updated_page_ids.append(int(page.id))
        if not dry_run:
            await index_service.rebuild_page_version_index(
                page=page,
                page_version=page_version,
                page_content=page_version.content or "",
                file_type=page_version.file_type,
            )

    if not dry_run and updated_page_ids:
        await session.commit()

    return {
        "dry_run": dry_run,
        "workspace_id": workspace_id,
        "scanned_count": len(rows),
        "archived_page_count": archived_page_count,
        "updated_count": len(updated_page_ids),
        "unchanged_count": unchanged_count,
        "updated_page_ids": updated_page_ids,
    }


async def _load_component_usages_by_versions(
    session: AsyncSession,
    page_version_ids: list[int],
) -> dict[int, set[str]]:
    """批量加载页面版本当前的组件标签使用集合，供幂等 diff 比较。"""

    if not page_version_ids:
        return {}
    rows = (
        await session.execute(
            select(
                PageVersionComponentUsage.page_version_id,
                PageVersionComponentUsage.component_name,
            ).where(PageVersionComponentUsage.page_version_id.in_(page_version_ids))
        )
    ).all()
    grouped: dict[int, set[str]] = {version_id: set() for version_id in page_version_ids}
    for version_id, component_name in rows:
        grouped.setdefault(int(version_id), set()).add(str(component_name))
    return grouped


def build_parser() -> argparse.ArgumentParser:
    """构建命令行参数解析器。"""

    parser = argparse.ArgumentParser(description="回填受保护页面当前版本的 AssetHelper 资源索引。")
    parser.add_argument("--workspace-id", type=int, help="仅处理指定工作空间下的页面。")
    parser.add_argument("--dry-run", action="store_true", help="仅统计需更新页面，不写入数据库。")
    return parser


async def async_main(argv: list[str] | None = None) -> int:
    """CLI 异步入口。"""

    args = build_parser().parse_args(argv)
    load_backend_env_for_cli()
    async with get_session_factory()() as session:
        payload = await backfill_page_asset_helper_index(
            session,
            workspace_id=args.workspace_id,
            dry_run=args.dry_run,
        )
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


def main() -> None:
    """CLI 同步入口。"""

    raise SystemExit(asyncio.run(async_main()))


if __name__ == "__main__":
    main()
