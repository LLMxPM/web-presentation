"""文件功能：聚合后台管理端所有 API 路由。"""

from fastapi import APIRouter

from app.api.routes import (
    access_tokens,
    admin_backups,
    admin_restore,
    admin_settings,
    agents,
    asset_render_hint_backfill_jobs,
    assets,
    auth,
    build_jobs,
    client_logs,
    components,
    fonts,
    membership,
    model_catalog,
    model_configs,
    page_screenshot_jobs,
    page_visual_edit,
    pages,
    preview,
    projects,
    runtime_kit,
    styles,
    system,
    template_packages,
    testing_readiness,
    themes,
    users,
    workspaces,
)
from app.api.routes.external import v1_router

api_router = APIRouter()
api_router.include_router(v1_router)
api_router.include_router(auth.router, prefix="/auth", tags=["auth"])
api_router.include_router(access_tokens.router, prefix="/access-tokens", tags=["access-tokens"])
api_router.include_router(users.router, tags=["users"])
api_router.include_router(admin_backups.router, prefix="/admin/backups", tags=["admin-backups"])
api_router.include_router(admin_restore.router, prefix="/admin/backups/restores", tags=["admin-backups"])
api_router.include_router(admin_settings.router, prefix="/v1/admin/settings", tags=["admin-settings"])
api_router.include_router(admin_settings.router, prefix="/admin/settings", tags=["admin-settings"], include_in_schema=False)
api_router.include_router(agents.router, tags=["agents"])
api_router.include_router(client_logs.router, prefix="/client-logs", tags=["client-logs"])
api_router.include_router(model_configs.router, tags=["model-configs"])
api_router.include_router(model_catalog.router, tags=["model-catalog"])
api_router.include_router(membership.router, tags=["membership"])
api_router.include_router(workspaces.router, prefix="/workspaces", tags=["workspaces"])
api_router.include_router(projects.router, prefix="/projects", tags=["projects"])
api_router.include_router(pages.router, prefix="/pages", tags=["pages"])
api_router.include_router(page_visual_edit.router, prefix="/pages", tags=["page-visual-edit"])
api_router.include_router(page_screenshot_jobs.router, tags=["page-screenshot-jobs"])
api_router.include_router(components.router, prefix="/components", tags=["components"])
api_router.include_router(runtime_kit.router, prefix="/runtime-kit", tags=["runtime-kit"])
api_router.include_router(assets.router, tags=["assets"])
api_router.include_router(asset_render_hint_backfill_jobs.router, tags=["asset-render-hint-backfill-jobs"])
api_router.include_router(fonts.router, tags=["fonts"])
api_router.include_router(themes.router, tags=["themes"])
api_router.include_router(styles.router, tags=["styles"])
api_router.include_router(system.router, tags=["system"])
api_router.include_router(template_packages.router, tags=["template-packages"])
api_router.include_router(preview.router_admin, prefix="/projects", tags=["preview"])
api_router.include_router(preview.router_access, tags=["preview"])
api_router.include_router(build_jobs.router, tags=["build-jobs"])
api_router.include_router(testing_readiness.router, prefix="/testing", tags=["testing"])
