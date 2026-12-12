"""文件功能：集中定义 External API 操作权限与 HTTP 契约，作为鉴权、能力披露和防漂移测试的单一事实源。"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Literal, Tuple


@dataclass(frozen=True)
class ExternalOperationSpec:
    """External API 外部操作元数据规格。"""

    operation_key: str
    scopes: Tuple[str, ...]
    is_public: bool = False
    is_external: bool = True
    exempt_workspace_header: bool = False
    requires_idempotency_key: bool = False
    description: str = ""
    scope_mode: Literal["all", "any"] = "all"
    http_method: str = "GET"
    path_template: str = ""
    workspace_action: str = "edit"


def _workspace_action(key: str, method: str) -> str:
    """读取最新截图可能触发持久任务，个人 Mutation 也不向只读成员开放。"""
    if key.startswith("jobs.mutation.") or key == "page.screenshot.latest":
        return "edit"
    if key in {"project.preview", "page.preview", "page.version.preview"}:
        return "preview"
    return "read" if method == "GET" else "edit"


OPERATION_REGISTRY: dict[str, ExternalOperationSpec] = {
    # System
    "system.version": ExternalOperationSpec(
        "system.version", (), is_public=True, description="获取服务端版本信息"
    ),
    "system.health": ExternalOperationSpec(
        "system.health", (), is_public=True, description="服务健康检查探活"
    ),
    "system.capabilities": ExternalOperationSpec(
        "system.capabilities", (), is_public=False, description="查询外部 API 功能矩阵与系统限制"
    ),

    # Auth & Workspace & Operations
    "auth.whoami": ExternalOperationSpec(
        "auth.whoami", (), is_public=False, exempt_workspace_header=True, description="查询当前 PAT 身份及授权空间"
    ),
    "workspace.list": ExternalOperationSpec(
        "workspace.list", ("workspace:read",), is_public=False, exempt_workspace_header=True, description="列出已授权的工作空间"
    ),
    "workspace.get": ExternalOperationSpec(
        "workspace.get", ("workspace:read",), is_public=False, description="获取工作空间详情与可用能力"
    ),
    "standards.page": ExternalOperationSpec(
        "standards.page", ("page:read",), is_public=False, description="获取页面开发标准 Markdown 规范"
    ),
    "standards.component": ExternalOperationSpec(
        "standards.component", ("component:read",), is_public=False, description="获取工作空间组件开发标准 Markdown 规范"
    ),
    "validate.entity": ExternalOperationSpec(
        "validate.entity",
        ("page:read", "component:read"),
        description="校验页面或组件当前内容及候选内容",
        scope_mode="any",
    ),
    "runtime_kit.list": ExternalOperationSpec(
        "runtime_kit.list", ("workspace:read",), exempt_workspace_header=True, description="查询 Runtime Kit 公开能力目录"
    ),
    "runtime_kit.get": ExternalOperationSpec(
        "runtime_kit.get", ("workspace:read",), exempt_workspace_header=True, description="获取 Runtime Kit 能力详情"
    ),
    "font.list": ExternalOperationSpec(
        "font.list", ("asset:read",), description="查询工作空间注册字体"
    ),
    "font.get": ExternalOperationSpec(
        "font.get", ("asset:read",), description="获取单项字体 face 详情"
    ),
    "font.register": ExternalOperationSpec(
        "font.register", ("asset:write",), requires_idempotency_key=True, description="注册字体文件为 face"
    ),
    "font.update": ExternalOperationSpec(
        "font.update", ("asset:write",), requires_idempotency_key=True, description="更新字体 face 配置或调整归属字体族"
    ),
    "font_family.list": ExternalOperationSpec(
        "font_family.list", ("asset:read",), description="查询工作空间字体族列表"
    ),
    "font_family.get": ExternalOperationSpec(
        "font_family.get", ("asset:read",), description="获取单个字体族详情及 faces"
    ),
    "font_family.rename": ExternalOperationSpec(
        "font_family.rename", ("asset:write",), requires_idempotency_key=True, description="重命名字体族"
    ),

    # Project
    "project.list": ExternalOperationSpec(
        "project.list", ("project:read",), description="查询项目列表"
    ),
    "project.get": ExternalOperationSpec(
        "project.get", ("project:read",), description="获取项目详情、配置或路由树"
    ),
    "project.create": ExternalOperationSpec(
        "project.create", ("project:write",), requires_idempotency_key=True, description="创建新项目"
    ),
    "project.update": ExternalOperationSpec(
        "project.update", ("project:write",), requires_idempotency_key=True, description="更新项目元数据、配置、样式或整树替换路由"
    ),
    "project.archive": ExternalOperationSpec(
        "project.archive", ("project:write",), requires_idempotency_key=True, description="归档项目"
    ),
    "project.configuration.get": ExternalOperationSpec(
        "project.configuration.get", ("project:read",), description="获取项目结构化配置",
    ),
    "project.configuration.update": ExternalOperationSpec(
        "project.configuration.update", ("project:write",), requires_idempotency_key=True, description="更新项目结构化配置",
    ),
    "project.audio_cues.clear": ExternalOperationSpec(
        "project.audio_cues.clear", ("project:write",), requires_idempotency_key=True, description="清空项目 cue 绑定并保留音量设置",
    ),
    "project.route.get": ExternalOperationSpec(
        "project.route.get", ("project:read",), description="获取项目路由树"
    ),
    "project.route.update": ExternalOperationSpec(
        "project.route.update", ("project:write",), requires_idempotency_key=True, description="整体替换项目路由树",
    ),
    "project.apply_style": ExternalOperationSpec(
        "project.apply_style", ("project:write", "design-system:read"), requires_idempotency_key=True, description="将样式方案应用到项目",
    ),
    "project.build_assets.update": ExternalOperationSpec(
        "project.build_assets.update", ("project:write",), requires_idempotency_key=True, description="更新项目构建额外资源配置",
    ),
    "project.preview": ExternalOperationSpec(
        "project.preview",
        ("project:read", "preview:run"),
        description="创建项目预览地址",
        http_method="POST",
        path_template="/projects/{project_id}/preview-artifact",
    ),
    "project.build_job.artifact": ExternalOperationSpec(
        "project.build_job.artifact",
        ("project:read",),
        description="下载项目构建任务归档产物",
        http_method="GET",
        path_template="/projects/{project_id}/build-jobs/{job_id}/artifact",
    ),

    # Page
    "page.list": ExternalOperationSpec(
        "page.list", ("page:read",), description="查询项目页面列表"
    ),
    "page.get": ExternalOperationSpec(
        "page.get", ("page:read",), description="获取页面详情、Vue 源码、依赖或历史版本"
    ),
    "page.update": ExternalOperationSpec(
        "page.update",
        ("page:write",),
        requires_idempotency_key=True,
        description="更新页面标题、摘要或演讲备注",
        http_method="PATCH",
        path_template="/pages/{page_id}",
    ),
    "page.archive": ExternalOperationSpec(
        "page.archive", ("page:write",), requires_idempotency_key=True, description="归档页面"
    ),
    "page.screenshot.latest": ExternalOperationSpec(
        "page.screenshot.latest",
        ("page:read", "preview:run"),
        description="获取页面最新截图",
    ),
    "page.screenshot.content": ExternalOperationSpec(
        "page.screenshot.content",
        ("page:read",),
        description="读取页面已生成的截图产物",
        http_method="GET",
        path_template="/pages/{page_id}/screenshots/{screenshot_id}/content",
    ),
    "page.screenshot.job.create": ExternalOperationSpec(
        "page.screenshot.job.create",
        ("page:read", "preview:run"),
        requires_idempotency_key=True,
        description="提交页面截图任务，可携带临时时间轴选择器",
        http_method="POST",
        path_template="/pages/{page_id}/screenshot-jobs",
    ),
    "page.screenshot.job.status": ExternalOperationSpec(
        "page.screenshot.job.status",
        ("page:read",),
        description="查询页面截图任务状态与有界结果摘要",
        http_method="GET",
        path_template="/pages/{page_id}/screenshot-jobs/{job_id}",
    ),
    "page.screenshot.job.content": ExternalOperationSpec(
        "page.screenshot.job.content",
        ("page:read",),
        description="读取页面截图任务已生成的 PNG",
        http_method="GET",
        path_template="/pages/{page_id}/screenshot-jobs/{job_id}/content",
    ),
    "page.preview": ExternalOperationSpec(
        "page.preview",
        ("page:read", "preview:run"),
        description="创建单页面预览地址",
        http_method="POST",
        path_template="/pages/{page_id}/preview-artifact",
    ),
    "page.create": ExternalOperationSpec(
        "page.create", ("page:write",), requires_idempotency_key=True, description="提交页面异步创建任务",
        http_method="POST", path_template="/pages",
    ),
    "page.copy": ExternalOperationSpec(
        "page.copy", ("page:write",), requires_idempotency_key=True, description="复制页面到目标项目",
        http_method="POST", path_template="/pages/{page_id}/copy",
    ),
    "page.edit": ExternalOperationSpec(
        "page.edit", ("page:write",), requires_idempotency_key=True, description="提交页面异步源码编辑任务",
        http_method="POST", path_template="/pages/{page_id}/edits",
    ),
    "page.dependencies": ExternalOperationSpec(
        "page.dependencies", ("page:read",), description="查询页面当前版本依赖"
    ),
    "page.validate": ExternalOperationSpec(
        "page.validate", ("page:read",), description="校验页面当前或候选源码",
    ),
    "page.version.snapshot": ExternalOperationSpec(
        "page.version.snapshot",
        ("page:write",),
        requires_idempotency_key=True,
        description="将页面版本标记为重点快照或重命名已有重点快照",
        http_method="POST",
        path_template="/pages/{page_id}/versions/{version_no}/snapshot",
    ),
    "page.version.preview": ExternalOperationSpec(
        "page.version.preview",
        ("page:read", "preview:run"),
        description="基于页面历史版本创建短期预览地址",
        http_method="POST",
        path_template="/pages/{page_id}/versions/{version_no}/preview-artifact",
    ),


    # Component
    "component.create": ExternalOperationSpec(
        "component.create", ("component:write",), requires_idempotency_key=True, description="提交组件异步创建任务",
        http_method="POST", path_template="/components",
    ),
    "component.list": ExternalOperationSpec(
        "component.list", ("component:read",), description="查询工作空间组件列表（支持 suggested/all 过滤）"
    ),
    "component.get": ExternalOperationSpec(
        "component.get", ("component:read",), description="获取组件详情、SFC 源码或历史版本"
    ),
    "component.publish": ExternalOperationSpec(
        "component.publish", ("component:write",), requires_idempotency_key=True, description="发布组件草稿为正式版本"
    ),
    "component.update": ExternalOperationSpec(
        "component.update",
        ("component:write",),
        requires_idempotency_key=True,
        description="更新组件名称或摘要",
        http_method="PATCH",
        path_template="/components/{component_id}",
    ),
    "component.archive": ExternalOperationSpec(
        "component.archive", ("component:write",), requires_idempotency_key=True, description="归档工作空间组件"
    ),
    "component.dependencies": ExternalOperationSpec(
        "component.dependencies", ("component:read",), description="查询组件当前版本依赖",
    ),
    "component.edit": ExternalOperationSpec(
        "component.edit", ("component:write",), requires_idempotency_key=True, description="提交组件异步源码编辑任务",
        http_method="POST", path_template="/components/{component_id}/edits",
    ),
    "component.validate": ExternalOperationSpec(
        "component.validate", ("component:read",), description="校验组件当前或候选源码",
    ),

    # Asset
    "asset.list": ExternalOperationSpec(
        "asset.list", ("asset:read",), description="查询资产列表与标签"
    ),
    "asset.get": ExternalOperationSpec(
        "asset.get", ("asset:read",), description="获取资产详情或可编辑文本内容"
    ),
    "asset.file.get": ExternalOperationSpec(
        "asset.file.get",
        ("asset:read",),
        description="读取或下载资产二进制文件",
        http_method="GET",
        path_template="/assets/{asset_id}/file",
    ),
    "asset.upload": ExternalOperationSpec(
        "asset.upload", ("asset:write",), requires_idempotency_key=True, description="上传资产文件或图片"
    ),
    "asset.file.replace": ExternalOperationSpec(
        "asset.file.replace",
        ("asset:write",),
        requires_idempotency_key=True,
        description="按 ID 替换资产二进制文件（multipart file 与 expected_file_hash 版本基线）",
        http_method="POST",
        path_template="/assets/{asset_id}/replace",
    ),
    "asset.update": ExternalOperationSpec(
        "asset.update", ("asset:write",), requires_idempotency_key=True, description="更新可编辑资产内容或元数据"
    ),
    "asset.archive": ExternalOperationSpec(
        "asset.archive", ("asset:write",), requires_idempotency_key=True, description="归档资产"
    ),
    "asset.content.create": ExternalOperationSpec(
        "asset.content.create", ("asset:write",), requires_idempotency_key=True, description="创建文本内容资产",
        http_method="POST", path_template="/assets/content",
    ),
    "asset.content.get": ExternalOperationSpec(
        "asset.content.get", ("asset:read",), description="读取文本内容资产",
    ),
    "asset.content.update": ExternalOperationSpec(
        "asset.content.update", ("asset:write",), requires_idempotency_key=True, description="更新文本内容资产",
        http_method="PUT", path_template="/assets/{asset_id}/content",
    ),
    "asset.content.preview": ExternalOperationSpec(
        "asset.content.preview", ("asset:read",), description="预览文本内容资产差异",
        http_method="POST", path_template="/assets/{asset_id}/content/preview",
    ),
    "asset.copy": ExternalOperationSpec(
        "asset.copy", ("asset:write",), requires_idempotency_key=True, description="复制资产",
        http_method="POST", path_template="/assets/{asset_id}/copy",
    ),
    "asset.tags": ExternalOperationSpec(
        "asset.tags", ("asset:read",), description="查询资产标签",
    ),

    # Theme & Style
    "theme.list": ExternalOperationSpec(
        "theme.list", ("design-system:read",), description="查询主题列表"
    ),
    "theme.get": ExternalOperationSpec(
        "theme.get", ("design-system:read",), description="获取主题详情"
    ),
    "theme.create": ExternalOperationSpec(
        "theme.create", ("design-system:write",), requires_idempotency_key=True, description="创建新主题（支持图片与三槽字体配置，palette 缺省时填充默认色板）"
    ),
    "theme.update": ExternalOperationSpec(
        "theme.update", ("design-system:write",), requires_idempotency_key=True, description="更新主题设计配置（支持图片槽位清空/替换、三槽字体真值表切换，禁止修改 key）"
    ),
    "theme.copy": ExternalOperationSpec(
        "theme.copy", ("design-system:write",), requires_idempotency_key=True, description="复制主题"
    ),
    "theme.archive": ExternalOperationSpec(
        "theme.archive", ("design-system:write",), requires_idempotency_key=True, description="归档主题（带引用冲突校验）"
    ),

    "style.list": ExternalOperationSpec(
        "style.list", ("design-system:read",), description="查询样式方案列表"
    ),
    "style.get": ExternalOperationSpec(
        "style.get", ("design-system:read",), description="获取样式方案详情与配置"
    ),
    "style.create": ExternalOperationSpec(
        "style.create", ("design-system:write",), requires_idempotency_key=True, description="创建新样式方案",
        http_method="POST", path_template="/styles",
    ),
    "style.update": ExternalOperationSpec(
        "style.update", ("design-system:write",), requires_idempotency_key=True, description="更新样式方案元数据或配置"
    ),
    "style.copy": ExternalOperationSpec(
        "style.copy", ("design-system:write",), requires_idempotency_key=True, description="复制样式方案"
    ),
    "style.archive": ExternalOperationSpec(
        "style.archive", ("design-system:write",), requires_idempotency_key=True, description="归档样式方案"
    ),

    # Mutation Jobs
    "jobs.mutation.page.create": ExternalOperationSpec(
        "jobs.mutation.page.create", ("page:write",), requires_idempotency_key=True, description="提交页面异步创建任务",
        http_method="POST", path_template="/jobs/mutations/pages",
    ),
    "jobs.mutation.page.edit": ExternalOperationSpec(
        "jobs.mutation.page.edit", ("page:write",), requires_idempotency_key=True, description="提交页面异步源码编辑任务",
        http_method="POST", path_template="/jobs/mutations/pages/edits",
    ),
    "jobs.mutation.page.status": ExternalOperationSpec(
        "jobs.mutation.page.status", ("page:read",), description="查询页面 Mutation 任务状态与诊断"
    ),
    "jobs.mutation.page.cancel": ExternalOperationSpec(
        "jobs.mutation.page.cancel", ("page:write",), requires_idempotency_key=True, description="取消页面 Mutation 任务",
        http_method="POST", path_template="/jobs/mutations/{job_id}/cancel",
    ),
    "jobs.mutation.page.retry": ExternalOperationSpec(
        "jobs.mutation.page.retry", ("page:write",), requires_idempotency_key=True, description="重试可重试失败的页面 Mutation 任务",
        http_method="POST", path_template="/jobs/mutations/{job_id}/retry",
    ),
    "jobs.mutation.component.create": ExternalOperationSpec(
        "jobs.mutation.component.create", ("component:write",), requires_idempotency_key=True, description="提交组件异步创建任务",
        http_method="POST", path_template="/jobs/mutations/components",
    ),
    "jobs.mutation.component.edit": ExternalOperationSpec(
        "jobs.mutation.component.edit", ("component:write",), requires_idempotency_key=True, description="提交组件异步源码编辑任务",
        http_method="POST", path_template="/jobs/mutations/components/edits",
    ),
    "jobs.mutation.component.metadata": ExternalOperationSpec(
        "jobs.mutation.component.metadata", ("component:write",), requires_idempotency_key=True, description="提交组件元数据异步重校验任务",
        http_method="POST", path_template="/jobs/mutations/components/metadata",
    ),
    "jobs.mutation.component.status": ExternalOperationSpec(
        "jobs.mutation.component.status", ("component:read",), description="查询组件 Mutation 任务状态与诊断"
    ),
    "jobs.mutation.component.cancel": ExternalOperationSpec(
        "jobs.mutation.component.cancel", ("component:write",), requires_idempotency_key=True, description="取消组件 Mutation 任务",
        http_method="POST", path_template="/jobs/mutations/{job_id}/cancel",
    ),
    "jobs.mutation.component.retry": ExternalOperationSpec(
        "jobs.mutation.component.retry", ("component:write",), requires_idempotency_key=True, description="重试可重试失败的组件 Mutation 任务",
        http_method="POST", path_template="/jobs/mutations/{job_id}/retry",
    ),
}

# 为全部稳定 operation 冻结主 HTTP 路径；同一读取 operation 的附加视图继续由资源文档描述。
_OPERATION_HTTP_CONTRACTS: dict[str, tuple[str, str]] = {
    "system.version": ("GET", "/system/version"),
    "system.health": ("GET", "/system/health"),
    "system.capabilities": ("GET", "/workspaces/{workspace_id}/capabilities"),
    "auth.whoami": ("GET", "/auth/whoami"),
    "workspace.list": ("GET", "/workspaces"),
    "workspace.get": ("GET", "/workspaces/{workspace_id}"),
    "standards.page": ("GET", "/standards/page"),
    "standards.component": ("GET", "/standards/component"),
    "validate.entity": ("POST", "/validate/entity"),
    "runtime_kit.list": ("GET", "/runtime-kit"),
    "runtime_kit.get": ("GET", "/runtime-kit/{item}"),
    "font.list": ("GET", "/fonts"),
    "font.get": ("GET", "/fonts/{font_id}"),
    "font.register": ("POST", "/fonts"),
    "font.update": ("PATCH", "/fonts/{font_id}"),
    "font_family.list": ("GET", "/font-families"),
    "font_family.get": ("GET", "/font-families/{family_id}"),
    "font_family.rename": ("PATCH", "/font-families/{family_id}"),
    "project.list": ("GET", "/projects"),
    "project.get": ("GET", "/projects/{project_id}"),
    "project.create": ("POST", "/projects"),
    "project.update": ("PATCH", "/projects/{project_id}"),
    "project.archive": ("POST", "/projects/{project_id}/archive"),
    "project.configuration.get": ("GET", "/projects/{project_id}/configuration"),
    "project.configuration.update": ("PUT", "/projects/{project_id}/configuration"),
    "project.audio_cues.clear": ("POST", "/projects/{project_id}/audio-cues/clear"),
    "project.route.get": ("GET", "/projects/{project_id}/route-tree"),
    "project.route.update": ("PUT", "/projects/{project_id}/route-tree"),
    "project.apply_style": ("POST", "/projects/{project_id}/apply-style"),
    "project.build_assets.update": ("PUT", "/projects/{project_id}/build-assets"),
    "project.preview": ("POST", "/projects/{project_id}/preview-artifact"),
    "project.build_job.artifact": ("GET", "/projects/{project_id}/build-jobs/{job_id}/artifact"),
    "page.list": ("GET", "/projects/{project_id}/pages"),
    "page.get": ("GET", "/pages/{page_id}"),
    "page.update": ("PATCH", "/pages/{page_id}"),
    "page.create": ("POST", "/pages"),
    "page.copy": ("POST", "/pages/{page_id}/copy"),
    "page.edit": ("POST", "/pages/{page_id}/edits"),
    "page.dependencies": ("GET", "/pages/{page_id}/dependencies"),
    "page.validate": ("POST", "/pages/{page_id}/validate"),
    "page.version.snapshot": ("POST", "/pages/{page_id}/versions/{version_no}/snapshot"),
    "page.version.preview": ("POST", "/pages/{page_id}/versions/{version_no}/preview-artifact"),
    "page.archive": ("POST", "/pages/{page_id}/archive"),
    "page.screenshot.latest": ("GET", "/pages/{page_id}/screenshot"),
    "page.screenshot.content": ("GET", "/pages/{page_id}/screenshots/{screenshot_id}/content"),
    "page.screenshot.job.create": ("POST", "/pages/{page_id}/screenshot-jobs"),
    "page.screenshot.job.status": ("GET", "/pages/{page_id}/screenshot-jobs/{job_id}"),
    "page.screenshot.job.content": ("GET", "/pages/{page_id}/screenshot-jobs/{job_id}/content"),
    "page.preview": ("POST", "/pages/{page_id}/preview-artifact"),
    "component.list": ("GET", "/components"),
    "component.create": ("POST", "/components"),
    "component.get": ("GET", "/components/{component_id}"),
    "component.publish": ("POST", "/components/{component_id}/publish"),
    "component.update": ("PATCH", "/components/{component_id}"),
    "component.dependencies": ("GET", "/components/{component_id}/dependencies"),
    "component.edit": ("POST", "/components/{component_id}/edits"),
    "component.validate": ("POST", "/components/{component_id}/validate"),
    "component.archive": ("POST", "/components/{component_id}/archive"),
    "asset.list": ("GET", "/assets"),
    "asset.get": ("GET", "/assets/{asset_id}"),
    "asset.file.get": ("GET", "/assets/{asset_id}/file"),
    "asset.upload": ("POST", "/assets"),
    "asset.file.replace": ("POST", "/assets/{asset_id}/replace"),
    "asset.update": ("PATCH", "/assets/{asset_id}"),
    "asset.archive": ("POST", "/assets/{asset_id}/archive"),
    "asset.content.create": ("POST", "/assets/content"),
    "asset.content.get": ("GET", "/assets/{asset_id}/content"),
    "asset.content.update": ("PUT", "/assets/{asset_id}/content"),
    "asset.content.preview": ("POST", "/assets/{asset_id}/content/preview"),
    "asset.copy": ("POST", "/assets/{asset_id}/copy"),
    "asset.tags": ("GET", "/assets/tags"),
    "theme.list": ("GET", "/themes"),
    "theme.get": ("GET", "/themes/{theme_id}"),
    "theme.create": ("POST", "/themes"),
    "theme.update": ("PATCH", "/themes/{theme_id}"),
    "theme.copy": ("POST", "/themes/{theme_id}/copy"),
    "theme.archive": ("POST", "/themes/{theme_id}/archive"),
    "style.list": ("GET", "/styles"),
    "style.get": ("GET", "/styles/{style_id}"),
    "style.create": ("POST", "/styles"),
    "style.update": ("PATCH", "/styles/{style_id}"),
    "style.copy": ("POST", "/styles/{style_id}/copy"),
    "style.archive": ("POST", "/styles/{style_id}/archive"),
    "jobs.mutation.page.create": ("POST", "/jobs/mutations/pages"),
    "jobs.mutation.page.edit": ("POST", "/jobs/mutations/pages/edits"),
    "jobs.mutation.page.status": ("GET", "/jobs/mutations/{job_id}"),
    "jobs.mutation.page.cancel": ("POST", "/jobs/mutations/{job_id}/cancel"),
    "jobs.mutation.page.retry": ("POST", "/jobs/mutations/{job_id}/retry"),
    "jobs.mutation.component.create": ("POST", "/jobs/mutations/components"),
    "jobs.mutation.component.edit": ("POST", "/jobs/mutations/components/edits"),
    "jobs.mutation.component.metadata": ("POST", "/jobs/mutations/components/metadata"),
    "jobs.mutation.component.status": ("GET", "/jobs/mutations/{job_id}"),
    "jobs.mutation.component.cancel": ("POST", "/jobs/mutations/{job_id}/cancel"),
    "jobs.mutation.component.retry": ("POST", "/jobs/mutations/{job_id}/retry"),
}

if set(_OPERATION_HTTP_CONTRACTS) != set(OPERATION_REGISTRY):
    raise RuntimeError("External operation 注册表与 HTTP 契约映射不完整。")
for _operation_key, (_method, _path) in _OPERATION_HTTP_CONTRACTS.items():
    OPERATION_REGISTRY[_operation_key] = replace(
        OPERATION_REGISTRY[_operation_key],
        workspace_action=_workspace_action(_operation_key, _method),
        http_method=_method,
        path_template=_path,
    )

OPERATION_SCOPE_REQUIREMENTS: dict[str, tuple[str, ...]] = {
    k: v.scopes for k, v in OPERATION_REGISTRY.items()
}


ALL_VALID_SCOPES: set[str] = {
    "project:read",
    "project:write",
    "page:read",
    "page:write",
    "component:read",
    "component:write",
    "asset:read",
    "asset:write",
    "design-system:read",
    "design-system:write",
    "preview:run",
    "workspace:read",
}


def get_operation_spec(key: str) -> ExternalOperationSpec | None:
    """获取指定操作规格；不存在时返回 None。"""

    return OPERATION_REGISTRY.get(key)
