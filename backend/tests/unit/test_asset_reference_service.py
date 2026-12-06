"""文件功能：验证 AssetReferenceService 单一事实源、漏检补齐、死锁清理、回填脚本与批量性能边界。"""

from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy import event, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AppException
from app.core.time_utils import utc_now
from app.models.asset import WorkspaceAsset
from app.models.asset_binding import AssetReferenceBinding
from app.models.component_component_dependency import ComponentVersionComponentDependency
from app.models.component_resource import ComponentVersionComponentResource
from app.models.enums import AssetType, PageFileType, PageVersionStorageType, RecordStatus, UserRole, WorkspaceMemberRole
from app.models.font import WorkspaceFontConfig, WorkspaceFontFamily
from app.models.page import Page
from app.models.page_component_dependency import PageVersionComponentDependency
from app.models.page_version import PageVersion
from app.models.project_audio_cue import ProjectAudioCueBinding
from app.models.user import User
from app.models.workspace import Project, Workspace, WorkspaceMember
from app.models.workspace_component import WorkspaceComponent
from app.models.workspace_component_version import WorkspaceComponentVersion
from app.models.workspace_theme import WorkspaceTheme
from app.repositories.module_dependency_repository import DEPENDENCY_KIND_COMPONENT
from app.schemas.preview_size_preset import build_default_preview_size_presets
from app.scripts.backfill_page_asset_helper_index import backfill_page_asset_helper_index
from app.services.asset_binding_service import OWNER_KIND_PREVIEW_ARTIFACT
from app.services.asset_reference_service import AssetReferenceService
from app.services.asset_service import AssetService
from app.services.page_component_index_service import PageComponentIndexService
from app.services.project_service import ProjectService
from app.services.workspace_font_service import WorkspaceFontService
from app.services.workspace_theme_service import WorkspaceThemeService


async def _create_user_and_workspace(session: AsyncSession, suffix: str) -> tuple[User, Workspace]:
    """创建测试用户与工作空间。"""

    user = User(
        username=f"ref_user_{suffix}",
        password_hash="hash",
        display_name="Ref Test User",
        role=UserRole.WORKSPACE_USER.value,
        preview_size_presets=build_default_preview_size_presets(),
    )
    session.add(user)
    await session.flush()
    workspace = Workspace(
        code=f"ws-ref-{suffix}",
        name="Ref Workspace",
        created_by=user.id,
        updated_by=user.id,
        status=RecordStatus.ACTIVE.value,
    )
    session.add(workspace)
    await session.flush()
    session.add(
        WorkspaceMember(
            workspace_id=workspace.id,
            user_id=user.id,
            role=WorkspaceMemberRole.OWNER.value,
            status=RecordStatus.ACTIVE.value,
        )
    )
    await session.flush()
    return user, workspace


def _build_asset(
    workspace_id: int,
    *,
    name: str,
    asset_type: str = AssetType.ICON.value,
    status: str = RecordStatus.ARCHIVED.value,
    file_hash: str | None = None,
) -> WorkspaceAsset:
    """构造测试用工作空间静态资源记录。"""

    digest = file_hash or f"{abs(hash(name)) % (10 ** 12):012d}".ljust(64, "a")
    ext = ".woff2" if asset_type == AssetType.FONT.value else ".mp3" if asset_type == AssetType.AUDIO.value else ".svg"
    return WorkspaceAsset(
        workspace_id=workspace_id,
        name=name,
        file_name=f"{digest}{ext}",
        original_name=f"{name}{ext}",
        file_size=64,
        file_hash=digest,
        content_type="image/svg+xml",
        asset_type=asset_type,
        tags=[],
        status=status,
        archived_at=utc_now() if status == RecordStatus.ARCHIVED.value else None,
    )


async def _create_project(
    session: AsyncSession,
    workspace_id: int,
    user_id: int,
    *,
    code: str,
    name: str,
    deleted_at=None,
    build_extra_assets_json=None,
) -> Project:
    """构造测试用项目记录。"""

    project = Project(
        workspace_id=workspace_id,
        code=code,
        name=name,
        theme_config_yaml="themes: {}",
        status=RecordStatus.ACTIVE.value,
        deleted_at=deleted_at,
        build_extra_assets_json=build_extra_assets_json,
        created_by=user_id,
        updated_by=user_id,
    )
    session.add(project)
    await session.flush()
    return project


async def _create_page_with_version(
    session: AsyncSession,
    *,
    workspace_id: int,
    project_id: int | None,
    user_id: int,
    code: str,
    title: str,
    content: str,
    status: str = RecordStatus.ACTIVE.value,
    rebuild_index: bool = True,
) -> tuple[Page, PageVersion]:
    """创建页面及当前版本，可选是否同步重建页面组件资源索引。"""

    page = Page(
        code=code,
        page_content=content,
        current_version_no=1,
        file_type=PageFileType.VUE.value,
        title=title,
        status=status,
        workspace_id=workspace_id,
        project_id=project_id,
        created_by=user_id,
        updated_by=user_id,
    )
    session.add(page)
    await session.flush()
    version = PageVersion(
        page_id=page.id,
        version_no=1,
        version_label="v1",
        file_type=PageFileType.VUE.value,
        storage_type=PageVersionStorageType.SNAPSHOT.value,
        content=content,
        created_by=user_id,
    )
    session.add(version)
    await session.flush()
    if rebuild_index:
        await PageComponentIndexService(session).rebuild_page_version_index(
            page=page,
            page_version=version,
            page_content=content,
            file_type=PageFileType.VUE.value,
        )
    return page, version


async def test_soft_deleted_theme_and_project_cues_and_expired_binding_do_not_deadlock_delete(
    app_session: AsyncSession,
) -> None:
    """软删除主题、软删除项目页面/cue 残留与过期运行态绑定均不再阻断或死锁资源删除。"""

    user, workspace = await _create_user_and_workspace(app_session, "deadlock_cleanup")
    icon_asset = _build_asset(workspace.id, name="orphan_icon")
    audio_asset = _build_asset(workspace.id, name="orphan_cue", asset_type=AssetType.AUDIO.value)
    page_icon = _build_asset(workspace.id, name="soft_proj_page_icon")
    model_asset = _build_asset(workspace.id, name="expired_model", asset_type=AssetType.MODEL3D.value)
    app_session.add_all([icon_asset, audio_asset, page_icon, model_asset])
    await app_session.flush()

    soft_theme = WorkspaceTheme(
        workspace_id=workspace.id,
        key="deleted-theme",
        name="已软删主题",
        logo_asset_id=icon_asset.id,
        heading_font_label="Sans",
        body_font_label="Sans",
        code_font_label="Mono",
        palette={},
        deleted_at=utc_now(),
        created_by=user.id,
        updated_by=user.id,
    )
    app_session.add(soft_theme)

    soft_project_via_service = await _create_project(
        app_session,
        workspace.id,
        user.id,
        code="PRJ_DEL_SVC",
        name="服务软删项目",
    )
    legacy_soft_project = await _create_project(
        app_session,
        workspace.id,
        user.id,
        code="PRJ_DEL_LEGACY",
        name="历史软删项目",
        deleted_at=utc_now(),
    )
    app_session.add_all(
        [
            ProjectAudioCueBinding(project_id=soft_project_via_service.id, cue_key="click", asset_id=audio_asset.id),
            ProjectAudioCueBinding(project_id=legacy_soft_project.id, cue_key="legacy", asset_id=audio_asset.id),
            AssetReferenceBinding(
                workspace_id=workspace.id,
                owner_kind=OWNER_KIND_PREVIEW_ARTIFACT,
                owner_key="rt_expired_1",
                resource_name=model_asset.name,
                asset_id=model_asset.id,
                file_hash=model_asset.file_hash,
                expires_at=utc_now() - timedelta(minutes=10),
            ),
        ]
    )
    await _create_page_with_version(
        app_session,
        workspace_id=workspace.id,
        project_id=legacy_soft_project.id,
        user_id=user.id,
        code="PAGE_SOFT_PRJ",
        title="软删项目下的页面",
        content='<template><Icon name="soft_proj_page_icon" /></template>',
    )
    await app_session.commit()

    # ProjectService.delete 软删项目时应同事务清理 cue 绑定。
    await ProjectService(app_session).delete(soft_project_via_service.id, user_id=user.id)
    remaining_svc_cues = (
        await app_session.scalars(
            select(ProjectAudioCueBinding).where(ProjectAudioCueBinding.project_id == soft_project_via_service.id)
        )
    ).all()
    assert remaining_svc_cues == []

    ref_service = AssetReferenceService(app_session)
    asset_service = AssetService(app_session)
    for target in (icon_asset, audio_asset, page_icon, model_asset):
        summary = await ref_service.preview_asset_references(workspace.id, target.id)
        assert summary.total_count == 0
        assert summary.has_references is False
        assert summary.can_delete is True
        await asset_service.delete_asset(workspace.id, target.id)
        assert await app_session.get(WorkspaceAsset, target.id) is None


async def test_archived_component_version_referenced_by_effective_page_blocks_delete(
    app_session: AsyncSession,
) -> None:
    """被有效页面直接或传递依赖的已归档组件发布版本阻断删除；无人依赖的归档组件版本不阻断。"""

    user, workspace = await _create_user_and_workspace(app_session, "archived_comp")
    referenced_icon = _build_asset(workspace.id, name="comp_used_icon")
    unused_icon = _build_asset(workspace.id, name="comp_unused_icon")
    app_session.add_all([referenced_icon, unused_icon])
    await app_session.flush()

    used_comp = WorkspaceComponent(
        workspace_id=workspace.id,
        code="CMP_ARCH_USED",
        content='<template><Icon name="comp_used_icon" /></template>',
        current_version_no=1,
        draft_base_version_no=1,
        name="归档但仍被引用组件",
        import_name="CmpArchUsed",
        status=RecordStatus.ARCHIVED.value,
        created_by=user.id,
        updated_by=user.id,
    )
    unused_comp = WorkspaceComponent(
        workspace_id=workspace.id,
        code="CMP_ARCH_UNUSED",
        content='<template><Icon name="comp_unused_icon" /></template>',
        current_version_no=1,
        draft_base_version_no=1,
        name="归档且无人引用组件",
        import_name="CmpArchUnused",
        status=RecordStatus.ARCHIVED.value,
        created_by=user.id,
        updated_by=user.id,
    )
    app_session.add_all([used_comp, unused_comp])
    await app_session.flush()

    used_ver = WorkspaceComponentVersion(
        component_id=used_comp.id,
        version_no=1,
        version_label="v1",
        file_type=PageFileType.VUE.value,
        content=used_comp.content,
        created_by=user.id,
    )
    unused_ver = WorkspaceComponentVersion(
        component_id=unused_comp.id,
        version_no=1,
        version_label="v1",
        file_type=PageFileType.VUE.value,
        content=unused_comp.content,
        created_by=user.id,
    )
    app_session.add_all([used_ver, unused_ver])
    await app_session.flush()

    app_session.add_all(
        [
            ComponentVersionComponentResource(
                workspace_id=workspace.id,
                component_id=used_comp.id,
                component_version_id=used_ver.id,
                component_name="Icon",
                resource_attr="name",
                resource_name="comp_used_icon",
            ),
            ComponentVersionComponentResource(
                workspace_id=workspace.id,
                component_id=unused_comp.id,
                component_version_id=unused_ver.id,
                component_name="Icon",
                resource_attr="name",
                resource_name="comp_unused_icon",
            ),
        ]
    )

    project = await _create_project(app_session, workspace.id, user.id, code="PRJ_ARCH_CMP", name="页面依赖项目")
    _, page_ver = await _create_page_with_version(
        app_session,
        workspace_id=workspace.id,
        project_id=project.id,
        user_id=user.id,
        code="PAGE_USES_ARCH_CMP",
        title="引用归档组件页",
        content="<template><CmpArchUsed /></template>",
    )
    app_session.add(
        PageVersionComponentDependency(
            page_id=page_ver.page_id,
            page_version_id=page_ver.id,
            dependency_kind=DEPENDENCY_KIND_COMPONENT,
            component_id=used_comp.id,
            component_version_id=used_ver.id,
            component_code=used_comp.code,
            component_version_no=1,
        )
    )

    # 额外构造传递依赖：有效页面 -> active 组件 -> archived 组件。
    transitive_icon = _build_asset(workspace.id, name="comp_transitive_icon")
    app_session.add(transitive_icon)
    await app_session.flush()
    wrapper_comp = WorkspaceComponent(
        workspace_id=workspace.id,
        code="CMP_WRAPPER",
        content="<template><CmpTransitive /></template>",
        current_version_no=1,
        draft_base_version_no=1,
        name="外层活跃组件",
        import_name="CmpWrapper",
        status=RecordStatus.ACTIVE.value,
        created_by=user.id,
        updated_by=user.id,
    )
    transitive_comp = WorkspaceComponent(
        workspace_id=workspace.id,
        code="CMP_TRANSITIVE",
        content='<template><Icon name="comp_transitive_icon" /></template>',
        current_version_no=1,
        draft_base_version_no=1,
        name="传递归档组件",
        import_name="CmpTransitive",
        status=RecordStatus.ARCHIVED.value,
        created_by=user.id,
        updated_by=user.id,
    )
    app_session.add_all([wrapper_comp, transitive_comp])
    await app_session.flush()
    wrapper_ver = WorkspaceComponentVersion(
        component_id=wrapper_comp.id,
        version_no=1,
        version_label="v1",
        file_type=PageFileType.VUE.value,
        content=wrapper_comp.content,
        created_by=user.id,
    )
    transitive_ver = WorkspaceComponentVersion(
        component_id=transitive_comp.id,
        version_no=1,
        version_label="v1",
        file_type=PageFileType.VUE.value,
        content=transitive_comp.content,
        created_by=user.id,
    )
    app_session.add_all([wrapper_ver, transitive_ver])
    await app_session.flush()
    app_session.add_all(
        [
            ComponentVersionComponentResource(
                workspace_id=workspace.id,
                component_id=transitive_comp.id,
                component_version_id=transitive_ver.id,
                component_name="Icon",
                resource_attr="name",
                resource_name="comp_transitive_icon",
            ),
            ComponentVersionComponentDependency(
                component_id=wrapper_comp.id,
                component_version_id=wrapper_ver.id,
                dependency_kind=DEPENDENCY_KIND_COMPONENT,
                dependency_component_id=transitive_comp.id,
                dependency_component_version_id=transitive_ver.id,
                dependency_component_code=transitive_comp.code,
                dependency_component_version_no=1,
            ),
            PageVersionComponentDependency(
                page_id=page_ver.page_id,
                page_version_id=page_ver.id,
                dependency_kind=DEPENDENCY_KIND_COMPONENT,
                component_id=wrapper_comp.id,
                component_version_id=wrapper_ver.id,
                component_code=wrapper_comp.code,
                component_version_no=1,
            ),
        ]
    )
    await app_session.commit()

    workspace_id = int(workspace.id)
    referenced_icon_id = int(referenced_icon.id)
    unused_icon_id = int(unused_icon.id)
    transitive_icon_id = int(transitive_icon.id)

    ref_service = AssetReferenceService(app_session)
    used_summary = await ref_service.preview_asset_references(workspace_id, referenced_icon_id)
    assert used_summary.component_version_count == 1
    assert used_summary.can_delete is False
    assert [r.code for r in used_summary.blocking_reasons] == ["ASSET_REFERENCED_BY_COMPONENT_VERSION"]

    transitive_summary = await ref_service.preview_asset_references(workspace_id, transitive_icon_id)
    assert transitive_summary.component_version_count == 1
    assert transitive_summary.can_delete is False

    with pytest.raises(AppException) as err:
        await AssetService(app_session).delete_asset(workspace_id, referenced_icon_id)
    assert err.value.code == "ASSET_DELETE_FORBIDDEN"

    unused_summary = await ref_service.preview_asset_references(workspace_id, unused_icon_id)
    assert unused_summary.component_version_count == 0
    assert unused_summary.can_delete is True
    await AssetService(app_session).delete_asset(workspace_id, unused_icon_id)


async def test_page_helper_index_and_backfill_including_archived_pages(app_session: AsyncSession) -> None:
    """页面与存量归档页面通过 JS helper 引用资源经回填后阻断删除，且支持 dry-run 与幂等。"""

    user, workspace = await _create_user_and_workspace(app_session, "helper_backfill")
    helper_bg = _build_asset(workspace.id, name="hero_bg")
    helper_src = _build_asset(workspace.id, name="helper_photo")
    helper_icon = _build_asset(workspace.id, name="helper_badge")
    app_session.add_all([helper_bg, helper_src, helper_icon])
    await app_session.flush()

    project = await _create_project(app_session, workspace.id, user.id, code="PRJ_HELPER", name="Helper 项目")
    archived_page, _ = await _create_page_with_version(
        app_session,
        workspace_id=workspace.id,
        project_id=project.id,
        user_id=user.id,
        code="PAGE_ARCH_HELPER",
        title="存量归档页面",
        content=(
            "<script setup>\n"
            "const bg = useAssetBackground('hero_bg')\n"
            "const img = useAssetSrc('helper_photo')\n"
            "const icon = useIcon('helper_badge')\n"
            "</script><template><div /></template>"
        ),
        status=RecordStatus.ARCHIVED.value,
        rebuild_index=False,
    )
    await app_session.commit()

    # 未回填前无法命中；dry-run 只预览不写入。
    dry_result = await backfill_page_asset_helper_index(app_session, workspace_id=workspace.id, dry_run=True)
    assert dry_result["dry_run"] is True
    assert dry_result["scanned_count"] == 1
    assert dry_result["archived_page_count"] == 1
    assert dry_result["updated_count"] == 1
    assert dry_result["updated_page_ids"] == [archived_page.id]

    pre_summary = await AssetReferenceService(app_session).preview_asset_references(workspace.id, helper_bg.id)
    assert pre_summary.page_count == 0

    # 执行回填后，归档页面的 Helper 引用命中且可展示 page_status=archived。
    apply_result = await backfill_page_asset_helper_index(app_session, workspace_id=workspace.id, dry_run=False)
    assert apply_result["updated_count"] == 1

    # 幂等重跑应 0 更新。
    rerun_result = await backfill_page_asset_helper_index(app_session, workspace_id=workspace.id, dry_run=False)
    assert rerun_result["updated_count"] == 0
    assert rerun_result["unchanged_count"] == 1

    for target in (helper_bg, helper_src, helper_icon):
        summary = await AssetReferenceService(app_session).preview_asset_references(workspace.id, target.id)
        assert summary.page_count == 1
        assert summary.can_delete is False
        assert summary.references[0]["page_status"] == RecordStatus.ARCHIVED.value
        assert summary.references[0]["project_id"] == project.id
        assert summary.references[0]["project_name"] == project.name


async def test_build_extra_assets_and_component_version_font_not_short_circuited(
    app_session: AsyncSession,
) -> None:
    """build_extra_assets_json 阻断删除；组件版本同时引用图标与字体时不漏检字体声明。"""

    user, workspace = await _create_user_and_workspace(app_session, "extra_and_font")
    extra_img = _build_asset(workspace.id, name="dynamic_slide_img", asset_type=AssetType.IMAGE.value)
    font_asset = _build_asset(workspace.id, name="brand_font", asset_type=AssetType.FONT.value)
    app_session.add_all([extra_img, font_asset])
    await app_session.flush()

    await _create_project(
        app_session,
        workspace.id,
        user.id,
        code="PRJ_EXTRA",
        name="动态构建资源项目",
        build_extra_assets_json={"asset_names": ["dynamic_slide_img"]},
    )

    comp = WorkspaceComponent(
        workspace_id=workspace.id,
        code="CMP_ICON_AND_FONT",
        content=(
            "<script setup>const f = useAssetFontFamily('brand_font')</script>"
            '<template><Icon name="some_icon" /></template>'
        ),
        current_version_no=1,
        draft_base_version_no=1,
        name="图文混排字体组件",
        import_name="CmpIconAndFont",
        status=RecordStatus.ACTIVE.value,
        created_by=user.id,
        updated_by=user.id,
    )
    app_session.add(comp)
    await app_session.flush()
    comp_ver = WorkspaceComponentVersion(
        component_id=comp.id,
        version_no=1,
        version_label="v1",
        file_type=PageFileType.VUE.value,
        content=comp.content,
        created_by=user.id,
    )
    app_session.add(comp_ver)
    await app_session.flush()
    # 模拟组件版本已有非空的图标资源索引（历史上此处曾短路字体声明检测）。
    app_session.add(
        ComponentVersionComponentResource(
            workspace_id=workspace.id,
            component_id=comp.id,
            component_version_id=comp_ver.id,
            component_name="Icon",
            resource_attr="name",
            resource_name="some_icon",
        )
    )
    await app_session.commit()

    ref_service = AssetReferenceService(app_session)
    extra_summary = await ref_service.preview_asset_references(workspace.id, extra_img.id)
    assert extra_summary.project_build_extra_asset_count == 1
    assert extra_summary.can_delete is False
    assert [r.code for r in extra_summary.blocking_reasons] == ["ASSET_REFERENCED_BY_PROJECT_BUILD_EXTRA_ASSET"]

    font_summary = await ref_service.preview_asset_references(workspace.id, font_asset.id)
    assert font_summary.component_count == 1
    assert font_summary.component_version_count == 1
    assert font_summary.can_delete is False


async def test_readonly_enrich_and_theme_isolation_never_acquire_write_lock(
    app_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """只读列表增强不触发行写锁，且主题引用判定严格隔离工作空间和软删状态。"""

    user, workspace = await _create_user_and_workspace(app_session, "readonly_ws_a")
    _, other_workspace = await _create_user_and_workspace(app_session, "readonly_ws_b")

    font_asset = _build_asset(
        workspace.id,
        name="ui_sans_regular",
        asset_type=AssetType.FONT.value,
        status=RecordStatus.ACTIVE.value,
    )
    logo_asset = _build_asset(
        workspace.id,
        name="brand_logo",
        asset_type=AssetType.IMAGE.value,
        status=RecordStatus.ACTIVE.value,
    )
    app_session.add_all([font_asset, logo_asset])
    await app_session.flush()

    family = WorkspaceFontFamily(workspace_id=workspace.id, name="UI Sans")
    app_session.add(family)
    await app_session.flush()
    font_config = WorkspaceFontConfig(
        workspace_id=workspace.id,
        family_id=family.id,
        asset_id=font_asset.id,
        asset_name=font_asset.name,
        font_format="woff2",
        status=RecordStatus.ACTIVE.value,
    )
    app_session.add(font_config)
    app_session.add(
        WorkspaceTheme(
            workspace_id=workspace.id,
            key="active-theme",
            name="有效主题",
            heading_font_family_id=family.id,
            heading_font_label="UI Sans",
            body_font_label="Sans",
            code_font_label="Mono",
            palette={},
            created_by=user.id,
            updated_by=user.id,
        )
    )
    # 软删主题与其他工作空间主题即使写入了 logo_asset_id 也不应污染当前工作空间只读判定。
    app_session.add(
        WorkspaceTheme(
            workspace_id=other_workspace.id,
            key="other-theme",
            name="跨空间主题",
            logo_asset_id=logo_asset.id,
            heading_font_label="Sans",
            body_font_label="Sans",
            code_font_label="Mono",
            palette={},
            created_by=user.id,
            updated_by=user.id,
        )
    )
    app_session.add(
        WorkspaceTheme(
            workspace_id=workspace.id,
            key="soft-deleted-theme",
            name="软删主题",
            logo_asset_id=logo_asset.id,
            deleted_at=utc_now(),
            heading_font_label="Sans",
            body_font_label="Sans",
            code_font_label="Mono",
            palette={},
            created_by=user.id,
            updated_by=user.id,
        )
    )
    await app_session.commit()

    lock_calls: list[tuple[str, int]] = []

    async def _forbidden_lock(session, model, row_id):  # pragma: no cover - 命中即代表失败
        lock_calls.append((model.__name__, int(row_id)))
        raise AssertionError("只读列表不得触发行写锁")

    monkeypatch.setattr("app.services.font_reference_guard.acquire_row_write_lock", _forbidden_lock)

    assert await WorkspaceThemeService(app_session).is_asset_referenced(workspace.id, logo_asset.id) is False
    payloads = await WorkspaceFontService(app_session).enrich_asset_payloads(
        workspace.id,
        [font_asset, logo_asset],
        [{"id": font_asset.id}, {"id": logo_asset.id}],
    )
    assert lock_calls == []
    assert payloads[0]["delete_block_reason"] == "该字体已被项目主题引用，请先解除主题引用并删除字体配置。"
    assert payloads[1]["delete_block_reason"] is None


async def test_batch_delete_precheck_and_50_plus_assets_stay_constant_query_scale(
    app_session: AsyncSession,
) -> None:
    """批量预检与批量删除 55 个阻塞资源时 SQL 查询数量保持常数级（无 O(N×M) 退化）。"""

    user, workspace = await _create_user_and_workspace(app_session, "batch_scale")
    project = await _create_project(app_session, workspace.id, user.id, code="PRJ_SCALE", name="规模测试项目")

    assets: list[WorkspaceAsset] = []
    for idx in range(55):
        asset = _build_asset(workspace.id, name=f"scale_icon_{idx:03d}")
        assets.append(asset)
    app_session.add_all(assets)
    await app_session.flush()

    for idx in range(10):
        comp = WorkspaceComponent(
            workspace_id=workspace.id,
            code=f"CMP_SCALE_{idx:02d}",
            content=f'<template><Icon name="scale_icon_{idx:03d}" /></template>',
            current_version_no=1,
            draft_base_version_no=1,
            name=f"组件{idx}",
            import_name=f"CmpScale{idx}",
            status=RecordStatus.ACTIVE.value,
            created_by=user.id,
            updated_by=user.id,
        )
        app_session.add(comp)
        await app_session.flush()
        ver = WorkspaceComponentVersion(
            component_id=comp.id,
            version_no=1,
            version_label="v1",
            file_type=PageFileType.VUE.value,
            content=comp.content,
            created_by=user.id,
        )
        app_session.add(ver)
        await app_session.flush()
        app_session.add(
            ComponentVersionComponentResource(
                workspace_id=workspace.id,
                component_id=comp.id,
                component_version_id=ver.id,
                component_name="Icon",
                resource_attr="name",
                resource_name=f"scale_icon_{idx:03d}",
            )
        )

    project.build_extra_assets_json = {"asset_names": [f"scale_icon_{idx:03d}" for idx in range(55)]}
    await app_session.commit()

    sync_engine = app_session.get_bind()
    sql_count = 0

    def _count_queries(*_args):
        nonlocal sql_count
        sql_count += 1

    event.listen(sync_engine, "before_cursor_execute", _count_queries)
    try:
        result = await AssetService(app_session).batch_delete_assets(
            workspace.id,
            [item.id for item in assets],
        )
    finally:
        event.remove(sync_engine, "before_cursor_execute", _count_queries)

    assert result["succeeded_count"] == 0
    assert result["failed_count"] == 55
    assert sql_count < 25, f"55 个资源批量预检剪枝查询次数过高：{sql_count}"


async def test_unreferenced_historical_component_versions_are_relaxed_while_closure_and_drafts_remain_protected(
    app_session: AsyncSession,
) -> None:
    """WP5：无人引用的历史组件版本不再阻断资源删除；当前版、页面/草稿固定引用及传递闭包仍阻断。"""

    user, workspace = await _create_user_and_workspace(app_session, "wp5_history_closure")
    unused_old_icon = _build_asset(workspace.id, name="wp5_unused_old_icon")
    current_icon = _build_asset(workspace.id, name="wp5_current_icon")
    draft_pinned_icon = _build_asset(workspace.id, name="wp5_draft_pinned_icon")
    transitive_old_icon = _build_asset(workspace.id, name="wp5_transitive_old_icon")
    app_session.add_all([unused_old_icon, current_icon, draft_pinned_icon, transitive_old_icon])
    await app_session.flush()

    # 组件 A：v1 引用 unused_old_icon，当前 v2 引用 current_icon。
    comp_a = WorkspaceComponent(
        workspace_id=workspace.id,
        code="CMP_WP5_A",
        content='<template><Icon name="wp5_current_icon" /></template>',
        current_version_no=2,
        draft_base_version_no=2,
        name="组件A",
        import_name="CmpWp5A",
        status=RecordStatus.ACTIVE.value,
        created_by=user.id,
        updated_by=user.id,
    )
    # 组件 B：v1 引用 draft_pinned_icon，当前 v2 不引用。
    comp_b = WorkspaceComponent(
        workspace_id=workspace.id,
        code="CMP_WP5_B",
        content="<template><div>v2</div></template>",
        current_version_no=2,
        draft_base_version_no=2,
        name="组件B",
        import_name="CmpWp5B",
        status=RecordStatus.ACTIVE.value,
        created_by=user.id,
        updated_by=user.id,
    )
    # 组件 D：v1 引用 transitive_old_icon，当前 v2 不引用。
    comp_d = WorkspaceComponent(
        workspace_id=workspace.id,
        code="CMP_WP5_D",
        content="<template><div>v2</div></template>",
        current_version_no=2,
        draft_base_version_no=2,
        name="组件D",
        import_name="CmpWp5D",
        status=RecordStatus.ACTIVE.value,
        created_by=user.id,
        updated_by=user.id,
    )
    # 组件 C：活跃草稿固定引用 CMP_WP5_B v1，并包含非法动态 import（应被容错跳过不崩）。
    comp_c = WorkspaceComponent(
        workspace_id=workspace.id,
        code="CMP_WP5_C",
        content=(
            "<script setup>\n"
            "import CmpB from '@workspace-components/CMP_WP5_B/v/1'\n"
            "const dyn = () => import('./broken')\n"
            "</script><template><CmpB /></template>"
        ),
        current_version_no=0,
        draft_base_version_no=0,
        name="草稿引用者C",
        import_name="CmpWp5C",
        status=RecordStatus.ACTIVE.value,
        created_by=user.id,
        updated_by=user.id,
    )
    # 组件 E：当前发布版本 v1 依赖 CMP_WP5_D v1。
    comp_e = WorkspaceComponent(
        workspace_id=workspace.id,
        code="CMP_WP5_E",
        content="<script setup>import CmpD from '@workspace-components/CMP_WP5_D/v/1'</script><template><CmpD /></template>",
        current_version_no=1,
        draft_base_version_no=1,
        name="包装组件E",
        import_name="CmpWp5E",
        status=RecordStatus.ACTIVE.value,
        created_by=user.id,
        updated_by=user.id,
    )
    app_session.add_all([comp_a, comp_b, comp_d, comp_c, comp_e])
    await app_session.flush()

    ver_a1 = WorkspaceComponentVersion(
        component_id=comp_a.id,
        version_no=1,
        version_label="v1",
        file_type=PageFileType.VUE.value,
        content='<template><Icon name="wp5_unused_old_icon" /></template>',
        created_by=user.id,
    )
    ver_a2 = WorkspaceComponentVersion(
        component_id=comp_a.id,
        version_no=2,
        version_label="v2",
        file_type=PageFileType.VUE.value,
        content='<template><Icon name="wp5_current_icon" /></template>',
        created_by=user.id,
    )
    ver_b1 = WorkspaceComponentVersion(
        component_id=comp_b.id,
        version_no=1,
        version_label="v1",
        file_type=PageFileType.VUE.value,
        content='<template><Icon name="wp5_draft_pinned_icon" /></template>',
        created_by=user.id,
    )
    ver_b2 = WorkspaceComponentVersion(
        component_id=comp_b.id,
        version_no=2,
        version_label="v2",
        file_type=PageFileType.VUE.value,
        content="<template><div>v2</div></template>",
        created_by=user.id,
    )
    ver_d1 = WorkspaceComponentVersion(
        component_id=comp_d.id,
        version_no=1,
        version_label="v1",
        file_type=PageFileType.VUE.value,
        content='<template><Icon name="wp5_transitive_old_icon" /></template>',
        created_by=user.id,
    )
    ver_d2 = WorkspaceComponentVersion(
        component_id=comp_d.id,
        version_no=2,
        version_label="v2",
        file_type=PageFileType.VUE.value,
        content="<template><div>v2</div></template>",
        created_by=user.id,
    )
    ver_e1 = WorkspaceComponentVersion(
        component_id=comp_e.id,
        version_no=1,
        version_label="v1",
        file_type=PageFileType.VUE.value,
        content=comp_e.content,
        created_by=user.id,
    )
    app_session.add_all([ver_a1, ver_a2, ver_b1, ver_b2, ver_d1, ver_d2, ver_e1])
    await app_session.flush()

    app_session.add_all(
        [
            ComponentVersionComponentResource(
                workspace_id=workspace.id,
                component_id=comp_a.id,
                component_version_id=ver_a1.id,
                component_name="Icon",
                resource_attr="name",
                resource_name="wp5_unused_old_icon",
            ),
            ComponentVersionComponentResource(
                workspace_id=workspace.id,
                component_id=comp_a.id,
                component_version_id=ver_a2.id,
                component_name="Icon",
                resource_attr="name",
                resource_name="wp5_current_icon",
            ),
            ComponentVersionComponentResource(
                workspace_id=workspace.id,
                component_id=comp_b.id,
                component_version_id=ver_b1.id,
                component_name="Icon",
                resource_attr="name",
                resource_name="wp5_draft_pinned_icon",
            ),
            ComponentVersionComponentResource(
                workspace_id=workspace.id,
                component_id=comp_d.id,
                component_version_id=ver_d1.id,
                component_name="Icon",
                resource_attr="name",
                resource_name="wp5_transitive_old_icon",
            ),
            ComponentVersionComponentDependency(
                component_id=comp_e.id,
                component_version_id=ver_e1.id,
                dependency_kind=DEPENDENCY_KIND_COMPONENT,
                dependency_component_id=comp_d.id,
                dependency_component_version_id=ver_d1.id,
                dependency_component_code=comp_d.code,
                dependency_component_version_no=1,
            ),
        ]
    )
    await app_session.commit()

    ref_service = AssetReferenceService(app_session)
    unused_summary = await ref_service.preview_asset_references(workspace.id, unused_old_icon.id)
    assert unused_summary.component_version_count == 0
    assert unused_summary.can_delete is True

    current_summary = await ref_service.preview_asset_references(workspace.id, current_icon.id)
    assert current_summary.component_version_count == 1
    assert current_summary.can_delete is False

    draft_pinned_summary = await ref_service.preview_asset_references(workspace.id, draft_pinned_icon.id)
    assert draft_pinned_summary.component_version_count == 1
    assert draft_pinned_summary.can_delete is False

    transitive_summary = await ref_service.preview_asset_references(workspace.id, transitive_old_icon.id)
    assert transitive_summary.component_version_count == 1
    assert transitive_summary.can_delete is False

    await AssetService(app_session).delete_asset(workspace.id, unused_old_icon.id)
    assert await app_session.get(WorkspaceAsset, unused_old_icon.id) is None
