"""文件功能：将 Cookie 业务路由映射到空间动作，候选预览和主动执行默认需要编辑权限。"""

from fastapi import Request

from app.core.exceptions import AppException

PREVIEWS = {
    "create_preview_artifact", "create_page_version_preview_artifact", "create_component_preview_artifact",
    "create_component_version_preview_artifact", "create_workspace_asset_preview_artifact",
    "create_runtime_kit_component_preview_artifact", "renew_preview_artifact_access", "release_preview_artifact",
    "create_project_build_job_access",
}

# 这些命令可能修改内容、提交任意候选代码、打包源码或占用持久任务队列。
EDIT_COMMANDS = set("""
create_project update_project replace_project_routes replace_project_suggested_reference_assets
create_page copy_page_to_project batch_refresh_page_screenshots batch_refresh_page_screenshot_jobs
batch_download_page_screenshots update_page create_page_snapshot restore_page_version save_page_screenshot
create_page_screenshot_job apply_page_visual_edit create_page_visual_edit_preview_artifact cancel_page_screenshot_job
export_component_package validate_component_package_export validate_component_package_import import_component_package
upgrade_component_references create_component_source_preview_artifact create_component update_component
publish_component restore_component_version_to_draft archive_component restore_component
upload_asset_file create_workspace_asset_content preview_workspace_asset_content_diff update_workspace_asset_content
update_workspace_asset replace_workspace_asset_file copy_workspace_asset archive_workspace_asset
batch_archive_workspace_assets export_workspace_asset_package import_workspace_asset_package restore_workspace_asset
batch_restore_workspace_assets create_asset_render_hint_backfill_jobs create_workspace_font rename_workspace_font_family
update_workspace_font create_workspace_theme update_workspace_theme copy_workspace_theme export_workspace_style_package
validate_workspace_style_package_export validate_workspace_style_package_import import_workspace_style_package
create_workspace_style update_workspace_style copy_workspace_style validate_project_template_package_export
export_project_template_package validate_project_template_package_import import_project_template_package
create_project_template_package_preview_artifact create_project_build_job
""".split())

CONTENT_MODULES = {
    "projects", "pages", "components", "assets", "asset_render_hint_backfill_jobs", "page_screenshot_jobs",
    "page_visual_edit", "styles", "themes", "fonts", "template_packages", "build_jobs", "runtime_kit", "preview",
}


def action_for(module: str, endpoint: str, method: str) -> str:
    """成员和平台路由自带独立策略，未归类内容命令拒绝执行。"""
    if module == "agents":
        return "agent"
    if module not in CONTENT_MODULES:
        return "read"
    if method in ("GET", "HEAD"):
        return "read"
    if endpoint in PREVIEWS:
        return "preview"
    if method == "DELETE" or endpoint == "batch_delete_workspace_assets":
        return "delete"
    if endpoint in EDIT_COMMANDS:
        return "edit"
    raise AppException(403, "WORKSPACE_ACTION_DENIED", "未登记的空间写操作。")


def request_action(request: Request) -> str:
    """从 FastAPI 已解析的处理器判定动作，忽略客户端自报的角色或操作。"""
    endpoint = request.scope["endpoint"]
    return action_for(endpoint.__module__.split(".")[-1], endpoint.__name__, request.method)
