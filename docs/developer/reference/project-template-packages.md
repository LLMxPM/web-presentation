# 项目模板包

项目模板包用于把一个项目作为完整快照导出，并在其它工作空间导入为新项目。模板库网站不放在 `web-presentation` 仓库内；外部模板库只需要保存 `.wptemplate.zip` 原包，并读取包内元数据与截图进行展示。

## 包格式

模板包是 ZIP 文件，建议扩展名使用 `.wptemplate.zip`。v1 根结构如下：

```text
manifest.json
metadata/template.json
metadata/screenshots.json
screenshots/cover.png
screenshots/pages/<source_page_code>.png
project/project.json
project/routes.json
pages/<source_page_code>/page.json
pages/<source_page_code>/index.vue
components/<source_component_code>/component.json
components/<source_component_code>/index.vue
components/<source_component_code>/preview.schema.json
themes/<theme_key>.json
assets/<file_hash>/asset.json
assets/<file_hash>/<original_name>
fonts/font-configs.json
```

`manifest.json` 必须包含：

- `package_type`: 固定为 `web-presentation-project-template`
- `schema_version`: 当前版本为 `5`
- `template_path`: 固定为 `metadata/template.json`
- `screenshots_path`: 固定为 `metadata/screenshots.json`
- `project_path`: 固定为 `project/project.json`
- `routes_path`: 固定为 `project/routes.json`
- `page_count`、`component_count`、`asset_count`、`theme_count`、`font_count`

`metadata/template.json` 面向模板库展示，稳定字段包括 `slug`、`name`、`summary`、`description`、`author`、`page_count`、`page_width`、`page_height`、`aspect_ratio`、`runtime_kit_manifest_version`、`created_at`、`updated_at`。其中 `author` 由导出时的当前用户显示名称生成。当前项目模型没有维护 `language`、`license`、`content_types`、`style_keywords`、`category`、`tags`，导出包不得写入这些推测字段。

`metadata/screenshots.json` 面向模板库详情页展示，包含 `cover` 和 `pages`。导出请求通过 `screenshot_mode`（`none` / `cover` / `all`，默认 `none`）和 `refresh_screenshots`（默认 `true`，仅在非 `none` 模式生效）控制包内截图内容：

- `none`（默认）：不触发页面截图渲染，包内不写入 `screenshots/*.png`，仅写入空清单 `{"cover": null, "pages": []}`；适合日常项目备份与迁移，导出速度最快、包体积最小。
- `cover`：仅导出 1 张封面图 `screenshots/cover.png`（`pages` 为空列表）；当 `refresh_screenshots=true` 时仅刷新封面对应页面，适合用于导入需要封面主图的外部模板库。
- `all`：导出 `screenshots/cover.png` 与全部页面的 `screenshots/pages/<source_page_code>.png`；当 `refresh_screenshots=true` 时刷新全项目页面截图。

导入接口和临时预览不依赖 `metadata/screenshots.json` 或截图文件，缺失 `metadata/screenshots.json` 也可正常导入。当存在非空截图条目时，对应路径必须指向包内 `screenshots/` 目录下的实际文件。

## Backend API

- `POST /api/projects/{project_id}/template-package/export/validate`
- `POST /api/projects/{project_id}/template-package/export`
- `POST /api/workspaces/{workspace_id}/template-packages/import/validate`
- `POST /api/workspaces/{workspace_id}/template-packages/import`
- `POST /api/workspaces/{workspace_id}/template-packages/preview-artifact`

导出接口会收集项目配置、路由、页面源码、组件依赖闭包、资源、主题、字体配置、项目建议组件和建议资源。导入接口总是创建新项目，并按目标工作空间现有规则复用或阻断组件、资源、主题和字体冲突。

字体项在包内仍以扁平 `font_family` 字符串序列化（包格式不变）：导出时从字体族名称取值；导入时按名称 get-or-create 字体族后再创建字体文件，同名字体族自动合并。工作空间样式包和组件分享包的字体读写遵循同一规则。

## 外部模板库约定

模板库网站保存 `.wptemplate.zip` 原包。列表卡片读取 `metadata/template.json` 和 `screenshots/cover.png`，外部模板库导入强制要求提供封面截图，导出用于模板库上架的包时需将 `screenshot_mode` 设为 `cover` 或 `all`。用户下载归档文件后，通过 Editor 的“导入项目”入口导入。
