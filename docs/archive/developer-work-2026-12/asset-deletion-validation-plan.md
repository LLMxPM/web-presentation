# 资源删除与引用校验优化规划

规划日期：2026-12-06。状态：首批 WP1–WP4 与第二批 WP5 已全部实施并通过验证。本轮不含 MCP 交付。

基线：主仓 `dev` 分支 `21fd940`。`web-presentation-cli` 当前不暴露资源硬删除接口，只需保持 `AssetResponse.delete_block_reason` 字段语义与类型向后兼容（`packages/cli/src/wp/output_fields.py`），不涉及 CLI 破坏性变更。

## 1. 目标与非目标

### 目标

1. 消除「引用检查显示 0 引用，但执行删除报 409 / 外键死锁」问题。
2. 消除「页面 JS helper 调用、项目构建额外资源、仍被页面依赖的已归档组件版本、组件字体声明、先归档后预览/渲染的三维资源漏绑」等校验盲区。
3. 收敛预览 artifact 对 `model3d` 的过度锁定（无关预览不再把全空间活跃三维模型锁死 2 小时），同时保留对真实有效预览与动态引用预览的保护。
4. 在协议层面区分「存在引用（`has_references`）」与「允许硬删除（`can_delete`）」，统一单删与批删的结构化阻断原因，修复前端详情页遗漏 `project_audio_cue` 等引用类型的统计与展示。
5. 消除 `GET /assets` 只读接口触发数据库行写锁的问题，消除引用查询 N+1 与全量源码解析瓶颈，并守住批量删除并发窗口下的事务复核安全。

### 非目标

- 不改变「普通资源必须先归档再删除」的基础生命周期规则。
- 不向 AI 内容助手或 External API v1 开放资源硬删除能力。
- 不重构页面/组件/项目的软删除恢复机制，仅在资源删除与软删项目处做好外键及引用边界收敛。
- 不包含 MCP 服务及其工具、客户端的交付与验收。

### 分批交付策略

- **第一批（WP1–WP4，零行为争议、确定性缺陷与漏检修复，可直接推进）**：统一 `AssetReferenceService` 单一事实源、补齐全部漏检（含全量受保护页回填）、清理过期与软删外键死锁、收敛预览误占用并补齐归档资源绑定保护、扩展 `can_delete`/`blocking_reasons` 协议与前端展示、去除 `GET /assets` 行写锁与优化批量删除并发复核及性能。
- **第二批（WP5，涉及现有使用行为变更，定规则后再合入）**：放宽无人引用的历史组件版本阻断（纳入活跃草稿依赖起点并明确历史版本预览/恢复降级契约）、以及有效 `preview_artifact` 占用的显式失效/释放机制。

## 2. 现状与根因（已核实）

| 类别 | 问题现象与根因 | 代码证据 |
| :--- | :--- | :--- |
| 假阻断 / 死锁 | 交互预览 artifact 创建时拉取工作空间全量资源映射，并把全部 active `model3d` 写入 `asset_reference_bindings`，默认 TTL 7200 秒（2 小时），且 `preview_asset_references` 不展示该持有，导致前端显示「未发现引用阻断」但删除直接报 409 | `backend/app/services/asset_preview_service.py:58-98`、`backend/app/services/component_preview_service.py:130-135`、`backend/app/services/preview_service.py:141-148`、`backend/app/core/config.py:231` |
| 归档漏绑与动态预览路径 | `AssetBindingService._load_active_model3d_assets` 仅查 `status == ACTIVE`，但 `build_workspace_asset_snapshot` 允许解析 `archived` 根资源，导致先归档后创建预览/构建/渲染的 3D 资源漏绑；此外 `ProjectArtifactBuilder.collect_build_required_asset_names` 在遇到未配置 `build_extra_assets_json` 的动态引用时会直接抛 409，预览绑定不可直接复用该构建校验路径 | `backend/app/services/asset_binding_service.py:175-195`、`backend/app/services/project_artifact_builder.py:373-378`、`backend/app/services/project_artifact_builder.py:410-445` |
| 假阻断 / 死锁 | `protected_asset_ids` 已忽略 `expires_at < utc_now()` 的过期绑定，但 `AssetReferenceBinding.asset_id` 外键无级联且 `delete_asset` 未在删除前清理过期绑定；后台对账循环扫到前提交会触发 `IntegrityError` 被兜底成 409 | `backend/app/models/asset_binding.py:37`、`backend/app/services/asset_binding_service.py:160-173`、`backend/app/services/asset_service.py:828-841` |
| 假阻断 / 死锁 | `ProjectService.delete` 软删项目时不清理 `project_audio_cue_bindings`；`_list_project_audio_cue_references` 过滤了 `Project.deleted_at IS NULL`，引用检查显示 0 引用，但外键存在导致音频删除永久触发 `IntegrityError` | `backend/app/services/project_service.py:402-414`、`backend/app/models/project_audio_cue.py:21`、`backend/app/services/asset_service.py:980-993` |
| 历史版本与草稿边界 | `_list_component_version_references` 扫描 `ACTIVE` 组件的全部历史发布版本，旧版本曾经引用过的资源会永久无法删除；同时现有入口仍支持历史版本单独预览（`preview-artifact`）和恢复到草稿（`restore-to-draft`），且活跃草稿对旧版本的固定依赖不落入 `component_version_component_dependencies` 表，仅靠发布版闭包会漏掉被草稿引用的旧版本 | `backend/app/services/asset_service.py:1373-1403`、`backend/app/api/routes/components.py:283-312`、`backend/app/services/workspace_component_version_service.py:48-70` |
| 前后端割裂 | `_list_theme_references` 硬外键条件未过滤 `WorkspaceTheme.deleted_at IS NULL`；`delete_asset` 会先调 `_purge_soft_deleted_theme_asset_references` 清理，但前端 `deleteDetailAsset` 先调 `GET /references` 预检并直接拦截，导致永远走不到后端清理逻辑 | `backend/app/services/asset_service.py:1273-1310`、`editor/src/views/assets/useAssetDetail.ts:301-308` |
| 隐式阻断 | 软删项目不级联软删 `Page`，`_list_page_references` 仅过滤 `Page.deleted_at IS NULL`，导致已软删项目下的页面仍隐式阻断删除且前端无法查看或跳转所属项目 | `backend/app/services/project_service.py:402-414`、`backend/app/services/asset_service.py:1322-1350` |
| 校验漏检 | `PageComponentIndexService._collect_component_index` 仅解析模板 `<Icon>` / `<Asset*>` 标签，未像 `ComponentResourceIndexService` 一样索引 `useAssetSrc` / `useAssetBackground` / `resolveResourcePath` / `useIcon` 等静态 helper 调用，而构建时会强制校验这些 helper 资源存在 | `backend/app/services/page_component_index_service.py:219-223`、`backend/app/services/component_resource_index_service.py:56-57`、`backend/app/services/project_artifact_builder.py:472-484` |
| 校验漏检 | `Project.build_extra_assets_json` 配置的动态构建资源在打包时为必选资源，但 `preview_asset_references` 与 `delete_asset` 完全未校验 | `backend/app/services/project_artifact_builder.py:215-223`、`backend/app/ai/code_standards.py:58` |
| 校验漏检 | 已归档组件仍被活跃页面依赖时，构建与预览仍加载其发布版本；但 `_list_component_version_references` 过滤了 `WorkspaceComponent.status == ACTIVE`，导致被已归档组件引用的资源被误放行 | `backend/app/services/project_artifact_builder.py:652-667`、`backend/app/services/asset_service.py:1384` |
| 校验漏检 | `_list_component_version_references` 在索引表 `indexed_items` 非空时直接 `continue`，跳过 `_component_sources_reference_asset(..., include_font_declarations=True)`，导致同时引用资源与字体的组件版本漏检字体声明 | `backend/app/services/asset_service.py:1391-1402` |
| 协议与前端缺口 | `AssetReferenceSummary` 已返回 `project_audio_cue_count` 并计入 `has_references`，但前端详情页总计数、汇总文案与 `REFERENCE_GROUP_LABELS` 均未包含 `project_audio_cue`；且协议未区分「有引用」与「可删除」，单删 `AppException` 序列化文案字段为 `message`，而批删失败 DTO `AssetBatchOperationFailure` 字段为 `detail` | `backend/app/schemas/asset.py:292-297`、`backend/app/schemas/asset.py:340-365`、`backend/app/main.py:383-392`、`editor/src/views/assets/useAssetDetail.ts:102-112`、`editor/src/views/assets/AssetDetailDialog.vue:232-234`、`editor/src/views/asset-view-options.ts:71-77` |
| 锁与列表误导 | `WorkspaceFontService.enrich_asset_payloads` 仅检查主题与字体配置却输出 `delete_block_reason`（且被 `AssetManagerPanel.vue` 渲染为「已引用」徽标）；`is_asset_referenced` 缺 `workspace_id` 与 `deleted_at IS NULL` 过滤；字体分支调用 `is_last_referenced_font_face` 导致只读 `GET /assets` 触发 `acquire_row_write_lock` | `backend/app/services/workspace_font_service.py:546-574`、`backend/app/services/workspace_theme_service.py:462-474`、`backend/app/services/font_reference_guard.py:14-24`、`editor/src/components/project/AssetManagerPanel.vue:83-89` |
| 性能与体验 | `_list_component_version_references` N+1 查询未复用 `ComponentResourceIndexRepository.list_component_version_ids_by_resource_name`；`_list_component_references` 全量解析所有活跃组件；`batch_delete_assets` 放大 100 倍；409 报错无分类汇总且前端仅支持跳转组件 | `backend/app/repositories/component_resource_index_repository.py:69-77`、`backend/app/services/asset_service.py:700-733`、`editor/src/views/assets/useAssetDetail.ts:486-495` |

## 3. 核心设计决策与引用校验口径矩阵

### 单一事实源收口

新增 `backend/app/services/asset_reference_service.py`（`AssetReferenceService`），作为以下全部入口的唯一引用判定实现：

- 引用预览：`GET /api/workspaces/{workspace_id}/assets/{asset_id}/references`（`preview_asset_references`）
- 单项硬删除：`DELETE /api/workspaces/{workspace_id}/assets/{asset_id}`（`delete_asset`）
- 批量硬删除：`POST /api/workspaces/{workspace_id}/assets/batch-delete`（`batch_delete_assets`）
- 字体专用删除前置校验：`delete_workspace_font_with_asset`、`delete_unregistered_font_asset`

`AssetReferenceService` 同时支持**单资源查询**与**批量 `IN` 查询**，保证引用预览、单项删除预检、后端硬删除与批量删除拥有完全一致的阻断判定；同时在协议中明确拆分 `has_references`（是否存在任意引用或占用）与 `can_delete`（是否允许立即执行硬删除），避免前端把信息性提示或可释放状态与硬阻断混为一谈。

### 引用类型与阻断语义矩阵

| 引用类型（`kind`） | 判定范围 | 历史 / 归档 / 软删处理 | 是否阻断硬删除 | 删除前自动清理动作 |
| :--- | :--- | :--- | :--- | :--- |
| `theme`（主题） | `WorkspaceTheme.workspace_id == workspace_id` 且匹配 `logo_asset_id` / `invert_logo_asset_id` / `project_icon_asset_id` 或对应路径/名称字段 | 仅 `deleted_at IS NULL` 阻断；历史软删主题外键不计入有效引用 | 是（未软删主题） | 删除前硬清理已软删主题上的残留外键行 |
| `font`（字体配置） | `WorkspaceFontConfig.workspace_id == workspace_id` 且匹配 `asset_id` 或 `asset_name` | 保留已有字体注册保护语义 | 通用 `delete_asset` 阻断；字体专用接口按现有解除注册流程处理 | 无 |
| `page`（页面） | `Page.deleted_at IS NULL` 且（`Page.project_id IS NULL` 或对应 `Project.deleted_at IS NULL`）的 `current_version_no`；覆盖 `PageVersionComponentResource`（含 `AssetHelper`）与 `FONT` 声明 | 归档页面仍保留阻断（可恢复），并在明细返回 `page_status` / `project_id` / `project_name`；软删项目下的页面不计入有效阻断 | 是（有效页面） | 无 |
| `component`（组件草稿） | `WorkspaceComponent.workspace_id == workspace_id` 且 `status == ACTIVE`、`deleted_at IS NULL` 的草稿源码与 `preview_schema`（含 `FONT` 声明） | 仅活跃草稿；已归档或已软删组件草稿不再阻断 | 是 | 无 |
| `component_version`（组件发布版本） | **首批（WP1）**：保留 `ACTIVE` 未软删组件发布版本保护，并补齐「仍被有效页面依赖的已归档组件发布版本」与独立 `FONT` 声明检查；**第二批（WP5，已实施）**：收窄为「`ACTIVE` 组件当前最新版本 ∪ 有效页面/活跃组件草稿/当前发布版本依赖闭包命中的版本」 | 无人引用的历史旧版本放宽后不再永久锁死资源；其余命中版本阻断删除 | 是 | 无 |
| `project_audio_cue`（项目音效 cue） | `ProjectAudioCueBinding.asset_id == asset.id` 且 `Project.deleted_at IS NULL` | 已归档项目保留阻断；已软删项目不计入引用 | 是（未软删项目） | `ProjectService.delete` 软删项目时清理对应项目的 cue 绑定；`delete_asset` 删除前兜底清理所属项目 `deleted_at IS NOT NULL` 的残留绑定行 |
| `project_build_extra_asset`（项目构建额外资源） | `Project.workspace_id == workspace_id` 且 `Project.deleted_at IS NULL`，`build_extra_assets_json.asset_names` 命中 `asset.name` | 已归档项目保留阻断；已软删项目不计入 | 是 | 无 |
| `active_binding`（运行态资源持有） | `AssetReferenceBinding.asset_id IN (asset + history)` 且 `expires_at >= utc_now()`；建立绑定时按根资源（`source_asset_id IS NULL`，覆盖 `active` 与 `archived`）解析 | **首批（WP2）**：`release`、`render_request` 与缩小范围后的真实有效 `preview_artifact` 均保留硬阻断保护，仅清理已过期绑定；**第二批（WP5，已实施）**：提供 `DELETE /api/preview-artifacts/{artifact_id}` 显式失效自有或指定预览快照占用 | 是（所有未过期绑定） | 删除前显式清理 `expires_at < utc_now()` 的过期绑定行，彻底杜绝外键 `IntegrityError` |

## 4. 分阶段工作包与执行顺序

建议严格按 `WP1 → WP2 → WP3 → WP4`（第一批）顺序实施；`WP5`（第二批）在相应产品降级规则和验收用例确认后再实施。

### WP1：单一事实源 `AssetReferenceService`、死锁修复与索引漏检补齐（Backend P0）

**目标**：建立统一的引用校验单一事实源，解决外键死锁，补齐页面 JS helper、构建额外资源、仍被依赖的已归档组件版本与组件字体声明四类漏检。

**改动点**：

- 新增 `backend/app/services/asset_reference_service.py`：
  - 实现 `preview_asset_references`、`get_blocking_references` 与 `get_blocking_references_batch`；
  - 主题查询补齐 `workspace_id` 与 `WorkspaceTheme.deleted_at.is_(None)`；
  - 页面查询排除归属 `Project.deleted_at IS NOT NULL` 的孤儿页面，并返回 `project_id`、`project_name`、`page_status`；
  - 组件版本查询在原有 `ACTIVE` 组件版本基础上，补充通过 `PageVersionComponentDependency` / `ComponentVersionComponentDependency` 仍被有效页面依赖的**已归档组件发布版本**；修复 `AssetType.FONT` 在 `indexed_items` 非空时被 `continue` 短路的漏检；
  - 纳入 `Project.build_extra_assets_json` 校验（产出 `project_build_extra_asset`）；
  - 纳入未过期 `AssetReferenceBinding` 校验（产出 `active_binding`，含 `owner_kind`、`owner_key`、`expires_at`），使引用预览与删除阻断口径完全一致。
- 修改 `backend/app/services/asset_service.py`：
  - `preview_asset_references`、`delete_asset`、`batch_delete_assets`、`delete_workspace_font_with_asset`、`delete_unregistered_font_asset` 全部委托 `AssetReferenceService`；
  - `delete_asset` 删除前依次清理：已软删主题残留外键、已软删项目 `ProjectAudioCueBinding`、以及 `expires_at < utc_now()` 的过期 `AssetReferenceBinding` 行（不再强清未过期 `preview_artifact`）；
  - 409 `ASSET_DELETE_FORBIDDEN` 报错构造统一的结构化阻断原因（`blocking_reasons`）与汇总文案：单项删除写入 `AppException.detail`（经 `app/main.py` 序列化为响应顶层 `message`）与 `data: {"blocking_reasons": [...], "references": ...}`；批量删除写入 `failures[].detail` 及结构化阻断原因。
- 修改 `backend/app/services/project_service.py`：
  - `ProjectService.delete` 软删项目时，同事务清理该项目对应的 `ProjectAudioCueBinding` 记录。
- 修改 `backend/app/services/page_component_index_service.py`、新增 Alembic 数据迁移 `backend/migrations/versions/20261206_0100_backfill_page_asset_helper_index.py` 与辅助脚本 `backend/app/scripts/backfill_page_asset_helper_index.py`：
  - `_collect_component_index` 补充调用 `ResourceReferenceParser.collect_static_asset_call_names([page_content])`，以 `("AssetHelper", asset_name)` 写入 `PageVersionComponentResource`；
  - 存量受保护页面（`Page.deleted_at IS NULL` 且 `project_id IS NULL` 或所属 `Project.deleted_at IS NULL`，**必须包含 `status == archived` 的已归档页面**）当前版本的 `AssetHelper` 索引已通过 Alembic 数据迁移 `20261206_0100_backfill_page_asset_helper_index.py` 随 `alembic upgrade head` 自动幂等回填；`backfill_page_asset_helper_index.py` 保留作为可选 `--dry-run` 预检与人工修复工具。
- 修改 `backend/app/services/component_resource_index_service.py`：
  - 确保组件版本字体声明检查不被资源索引非空条件短路。

**门禁与退出条件**：

- `pnpm run test:backend:unit` 与 `pnpm run test:backend:api` 全绿。
- 新增测试用例覆盖：软删主题不再阻断预览与删除、软删项目残留音频 cue 可自动清理并成功删音频、过期 `AssetReferenceBinding` 不再触发 `IntegrityError`、被有效页面依赖的已归档组件版本不可删、页面与**存量归档页面**通过 `useAssetSrc` / `useAssetBackground` / `useIcon` 引用资源可阻断删除、`build_extra_assets_json` 阻断删除、组件版本同时引用图标与字体时不漏检字体。

**回滚说明**：

- 新建服务与索引追加逻辑无破坏性 DDL，代码层面可直接 revert；已回填的 `AssetHelper` 索引行与构建口径一致，不影响旧代码运行。

### WP2：收敛 `AssetReferenceBinding` 预览绑定范围并补齐归档保护（Backend P0）

**目标**：消除「无关预览把全空间 3D 模型锁死 2 小时」的假阻断，同时确保真实预览、动态预览与先归档后预览/渲染的三维资源均受正确保护。

**改动点**：

- 修改 `backend/app/services/asset_preview_service.py`：
  - 单资源预览 artifact 不再传入全量工作空间 `asset_metadata` 给 `bind_preview_artifact_model3d_assets`，仅针对当前被预览的目标资源（且仅当其为 `model3d` 时）建立绑定。
- 修改 `backend/app/services/preview_service.py`、`backend/app/services/component_preview_service.py`、`backend/app/services/runtime_kit_component_capability_service.py`：
  - 不可直接复用会在动态引用缺失补充配置时抛 `409 PROJECT_BUILD_DYNAMIC_ASSET_REFERENCE` 的 `ProjectArtifactBuilder.collect_build_required_asset_names`；
  - 新增不抛 409 的预览引用收集逻辑：当本次预览的页面/组件/主题/配置仅包含可静态解析的资源引用时，仅对模块图及配置**实际引用到的 `model3d` 资源**建立 `preview_artifact` 绑定；当存在未声明动态资源引用且未配全 `build_extra_assets_json` 时，保守保留预览动态回退路径，不阻断交互预览创建。
- 修改 `backend/app/services/asset_binding_service.py`：
  - 将 `_load_active_model3d_assets` 调整为 `_load_bindable_model3d_assets`（查询 `source_asset_id IS NULL` 且 `asset_type == MODEL3D`，覆盖 `active` 与 `archived` 根资源，与 `build_workspace_asset_snapshot` 保持一致），修复先归档后创建预览/构建/渲染任务时 3D 资源漏绑问题；
  - 补充 `list_active_bindings_for_assets(asset_ids)` 与 `release_expired_for_assets(asset_ids)` 供 `AssetReferenceService` 与 `delete_asset` 调用；
  - 保留对真实有效 `preview_artifact` 绑定的删除保护，不在 `delete_asset` 中强清尚有效的预览绑定。

**门禁与退出条件**：

- `uv run pytest backend/tests/unit/test_asset_binding_service.py backend/tests/api/test_workspace_model3d_assets.py` 全绿。
- 新增验证：
  - 预览资源 A、组件 X 或页面 Y 不再锁定同空间无关 3D 资源 B；
  - 真实被引用的 3D 资源在 `preview_artifact`、`release`、`render_request` 有效期内均受保护，到期后可删；
  - **先归档** 3D 资源，再发起引用它的预览 artifact、渲染请求或构建任务，仍能成功建立绑定并在到期前拦截删除；
  - 页面或组件存在未补充 `build_extra_assets_json` 的动态资源引用时，创建预览不报 409。

**回滚说明**：

- 回滚后恢复全空间绑定行为，无表结构变更。

### WP3：协议区分 `can_delete`、单/批删错误对齐与前端展示升级（Backend + Editor P1）

**目标**：让前后端严格区分「存在引用」与「可否删除」，补齐前端遗漏的引用分组、总计数、错误阻断与跳转定位。

**改动点**：

- 修改 `backend/app/schemas/asset.py`：
  - 新增 `AssetDeleteBlockingReason`（`code: str`、`kind: str`、`count: int`、`message: str`）；
  - `AssetReferenceSummary` 新增 `project_build_extra_asset_count: int = 0`、`active_binding_count: int = 0`、`blocking_reasons: list[AssetDeleteBlockingReason] = Field(default_factory=list)`，以及 `@computed_field total_count: int` 与 `@computed_field can_delete: bool`（与 `delete_asset` 最终允许判定严格一致）；
  - `AssetBatchOperationFailure` 保留现有 `asset_id` / `code` / `detail`，可选补充 `blocking_reasons`；
  - 引用明细项规范化补充上下文字段：`project_id`、`project_name`、`page_status`、`cue_key`、`owner_kind`、`owner_key`、`expires_at`。
- 运行 `pnpm run codegen:editor-api` 与 `pnpm run test:contracts:generated` 同步 OpenAPI 与 Editor 类型。
- 修改 `editor/src/views/asset-view-options.ts`：
  - `REFERENCE_GROUP_LABELS` 补齐 `project_audio_cue`（项目音效）、`project_build_extra_asset`（项目构建额外资源）、`active_binding`（在途任务占用），扩展 `AssetReferenceItem` 类型定义。
- 修改 `editor/src/views/assets/useAssetDetail.ts` 与 `editor/src/views/assets/AssetDetailDialog.vue`：
  - 用 `referenceSummary.value?.can_delete` 与 `blocking_reasons` 驱动删除前置判定与提示文案，不再仅用 `has_references`；
  - `referenceCountText` 直接读取后端 `total_count`（或 `references.length`），不再手写漏项加法；
  - 引用检查 Tab 汇总条动态遍历存在数量的分组渲染计数，补齐音效、构建额外资源与在途任务占用展示；
  - `formatReferenceName` 清晰展示页面所属项目（及归档标注）、音频 `cue_key`、任务类型与到期时间；
  - `canOpenReference` / `goToReference` 补齐页面、主题、字体与项目配置路由跳转；
  - `loadReferences()` 请求失败时明确中止后续删除确认弹窗，避免使用失效的旧状态放行。
- 复核 `editor/src/views/assets/useAssetBatchSelection.ts` 与 `editor/src/views/assets/AssetBatchToolbar.vue`：
  - 验证结构化 `failures[].detail` 能准确展示每条资源的分类阻断原因。

**门禁与退出条件**：

- `pnpm run codegen:editor-api` 无未提交漂移，`pnpm run test:contracts:generated` 全绿。
- `pnpm --filter editor test -- AssetsView.test.ts` 与 `pnpm run test:editor` 全绿；覆盖 `can_delete` 驱动、`project_audio_cue` / `project_build_extra_asset` / `active_binding` 展示与 `loadReferences()` 失败拦截用例。

**回滚说明**：

- 协议仅向 `AssetReferenceSummary` 与 `AssetBatchOperationFailure` 增加向后兼容字段，回滚 Schema 与前端并重跑 `codegen:editor-api` 即可。

### WP4：只读列表去写锁、批量预检剪枝与并发事务复核（Backend + Editor P2）

**目标**：消除只读 `GET /assets` 的行写锁风险，解决 N+1 与全量解析性能瓶颈，同时保证批量删除在并发写入窗口下不发生误删。

**改动点**：

- 修改 `backend/app/services/font_reference_guard.py` 与 `backend/app/services/workspace_font_service.py`：
  - 从 `is_last_referenced_font_face` 拆出无写锁的纯只读判定函数供 `enrich_asset_payloads` 使用，保留带 `acquire_row_write_lock` 的版本仅用于删除、停用、跨族移动等写事务。
- 修改 `backend/app/services/workspace_theme_service.py`：
  - `is_asset_referenced` 补齐 `workspace_id` 与 `deleted_at IS NULL` 过滤，并新增批量 `list_referenced_asset_ids(workspace_id, asset_ids)`。
- 修改 `backend/app/repositories/component_resource_index_repository.py` 与 `AssetReferenceService`：
  - 补充批量 `list_component_version_ids_by_resource_names(workspace_id, resource_names)` 复用索引反查，消除 N+1；
  - 组件草稿检查先做 SQL 候选粗筛再调用 `ResourceReferenceParser` 精确解析，避免全量解析工作空间所有活跃组件；
  - **批量删除并发安全设计**：`batch_delete_assets` 开头执行一次批量预检，但**仅作快速剪枝（fast-reject）**——命中的直接记入 `failures` 跳过；对通过预检、进入执行阶段的每一项，仍保留**逐项独立事务内的最终复核**（通过 `app/db/tx.acquire_row_write_lock` 锁定目标 `WorkspaceAsset` 行后再次执行单资源引用与绑定复核，再执行清理和删除），同时与逻辑名引用写入路径（页面/组件保存、项目 `build_extra_assets_json` 更新等）遵守一致的事务可见性与并发约束，维持逐项提交、部分成功的批量语义。
- 对齐 `AssetResponse.delete_block_reason` 与 `editor/src/components/project/AssetManagerPanel.vue`：
  - 统一列表响应中的 `delete_block_reason` 语义（保持 `str | None` 向后兼容 `web-presentation-cli`），并调整侧栏「已引用」徽标提示文案避免误导。

**门禁与退出条件**：

- `pnpm run test:backend:unit`、`pnpm run test:backend:api`、`pnpm run test:editor` 全绿。
- 新增验收用例覆盖：
  - `GET /assets` 只读请求不触发 `acquire_row_write_lock`；
  - **并发窗口保护**：「批量预检通过后、单条删除事务提交前，并发请求新建引用该资源 `name` 的页面或写入 `build_extra_assets_json`」，该资源必须在逐项事务复核中被 `409 / failure` 拦住，其余无引用资源仍可正常删除（验证部分成功语义）；
  - 批量删除 50+ 资源时查询次数保持常数级（无 O(N×M) 全表扫描）。

**回滚说明**：

- 纯查询路径优化与事务复核加固，无数据结构变更，可单模块 revert。

### WP5（第二批，已实施）：放宽历史组件版本与详情页预览释放

**已落地的行为与契约**：

1. **放宽无人引用的历史组件版本阻断**：
   - `AssetReferenceService._load_protected_component_version_ids` 统一计算以下三类起点的传递依赖闭包：`ACTIVE` 未软删组件当前最新版本 + 有效页面当前版本直接依赖 + 活跃组件草稿源码实时提取的固定组件版本（通过容错静态提取 `ComponentDependencyService.extract_workspace_component_refs` 补齐草稿不落表空白）；
   - `ComponentResourceIndexService.list_missing_asset_names_for_version` 负责检查版本及其传递依赖缺失的工作空间资源：
     - `GET /api/components/{id}/versions/{v}`（及 `/api/v1/...`）始终返回 200 与源码，并在 `missing_asset_names` / `warnings` 附带缺失告警，Editor 发布历史差异面板展示警告条；
     - `POST /api/components/{id}/versions/{v}/preview-artifact` 对历史版本（`version_no != current_version_no`）允许降级忽略缺失 Icon 与字体声明（`allow_missing_icons=True`、`allow_missing_explicit=True`）并返回 `missing_asset_names` / `warnings`（当前发布版本仍保持严格校验）；
     - `POST /api/components/{id}/versions/{v}/restore-to-draft` 默认在存在缺失资源时返回 409 `COMPONENT_VERSION_MISSING_ASSETS` 并附带 `missing_asset_names`；传入 `allow_missing_assets=true` 可确认强制恢复到草稿，Editor 在二次确认后重试恢复。
2. **有效 `preview_artifact` 占用的显式失效/释放**：
   - 后端新增 `DELETE /api/preview-artifacts/{artifact_id}`（`PreviewService.release_preview_artifact`）：严格校验所属项目/工作空间权限，先删除运行态 artifact 快照再释放 `OWNER_KIND_PREVIEW_ARTIFACT` 绑定（幂等返回释放计数，绝不触碰 `release` / `render_request`）；
   - 前端 `AssetPreviewFrame.vue` 与资源详情弹窗在切换资源、卸载、关闭弹窗时自动释放自有预览 artifact；当已归档资源仅被当前弹窗自有预览占用时，点击「删除」会在确认后先暂停并释放自有预览再执行删除；引用检查 Tab 为 `preview_artifact` 条目提供带二次确认的独立「释放」按钮。

## 5. 协议与数据变更清单

### 接口与 DTO 变更

1. `GET /api/workspaces/{workspace_id}/assets/{asset_id}/references`（`AssetReferenceSummary`）：
   - 新增字段：`project_build_extra_asset_count: int = 0`、`active_binding_count: int = 0`、`blocking_reasons: list[AssetDeleteBlockingReason]`；
   - 新增计算字段：`total_count: int`、`can_delete: bool`；
   - `references` 数组项追加可选上下文字段：`project_id`、`project_name`、`page_status`、`cue_key`、`owner_kind`、`owner_key`、`expires_at`。
2. `DELETE /api/workspaces/{workspace_id}/assets/{asset_id}`（409 `ASSET_DELETE_FORBIDDEN`）：
   - `AppException.detail` 携带分类汇总文本，经 `backend/app/main.py:383-392` 统一封装为响应体 `{"code": "ASSET_DELETE_FORBIDDEN", "message": "...", "data": {"blocking_reasons": [...], "references": ...}}`；注意单删错误文案字段为 **`message`**。
3. `POST /api/workspaces/{workspace_id}/assets/batch-delete`（`AssetBatchOperationResponse`）：
   - 逐项失败记录沿用 `AssetBatchOperationFailure`，错误文案字段为 **`detail`**（与单删 `message` 区分），可选携带 `blocking_reasons`；文案与 `blocking_reasons` 与单删共用同一生成逻辑。
4. 需运行 `pnpm run codegen:editor-api` 同步更新 `editor/src/types/openapi.json` 与生成的 TS 类型；`web-presentation-cli` 仅读取 `AssetResponse.delete_block_reason`，无破坏性影响。

### 数据库与存量数据

- 本轮不引入破坏性 DDL 迁移：过期 `AssetReferenceBinding` 与软删项目残留 `ProjectAudioCueBinding` 通过业务写入清理与删除前显式清理收口，严格遵守仓库 `app/db/` 方言边界（禁止在 `services/`、`repositories/` 中比较 `dialect.name` 或新增手写 `OperationalError` 重试循环）。
- **上线数据库升级**：存量受保护页面（含归档页 `status == archived`）当前版本的 `AssetHelper` 资源索引已纳入 Alembic 数据迁移 `backend/migrations/versions/20261206_0100_backfill_page_asset_helper_index.py`，随 `alembic upgrade head` 自动幂等完成；`backend/app/scripts/backfill_page_asset_helper_index.py` 保留作为可选 `--dry-run` 预检与人工修复入口。

## 6. 测试与门禁矩阵

| 阶段 | 覆盖重点 | 验证命令 |
| :--- | :--- | :--- |
| WP1 | 单一事实源校验、外键死锁清理、页面与**存量归档页面** Helper、额外构建资源阻断、归档被依赖组件版本、组件字体声明 | `pnpm run test:backend:unit`、`pnpm run test:backend:api`、`uv run pytest backend/tests/api/test_workspace_assets.py backend/tests/api/test_workspace_audio_assets.py backend/tests/api/test_workspace_fonts.py` |
| WP2 | `AssetReferenceBinding` 精确范围绑定、预览不锁无关 `model3d`、**先归档后预览/构建/渲染**绑定保护、动态引用预览不报 409 | `uv run pytest backend/tests/unit/test_asset_binding_service.py backend/tests/api/test_workspace_model3d_assets.py` |
| WP3 | OpenAPI 契约代码生成、`can_delete` 驱动、单删 `message` 与批删 `detail` 对齐、前端引用 Tab 展示与跳转、失败阻断 | `pnpm run codegen:editor-api`、`pnpm run test:contracts:generated`、`pnpm --filter editor test -- AssetsView.test.ts`、`pnpm run test:editor` |
| WP4 | 无写锁列表查询、批量预检剪枝 + **预检后并发新增引用拦截与部分成功**、主题过滤与索引反查性能 | `pnpm run test:backend:unit`、`pnpm run test:backend:api`、`pnpm run test:editor` |
| 全仓门禁 | 文档链接、模块边界与契约一致性 | `pnpm run test:repository` |

## 7. 风险、回滚与实施顺序约束

1. **存量受保护页 `AssetHelper` 索引漏回填风险**：已通过 Alembic 数据迁移 `backend/migrations/versions/20261206_0100_backfill_page_asset_helper_index.py` 在 `alembic upgrade head` 时自动扫描并补齐全部未删除受保护页面（含归档页）当前版本的 `AssetHelper` 索引，无需额外人工前置步骤；`backfill_page_asset_helper_index.py` 保留作为可选 `--dry-run` 预检与人工修复入口。
2. **并发新增逻辑名引用窗口**：资源逻辑 `name` 引用无数据库外键约束，批量删除不得信任批前预检快照直接删表；必须坚持「批量预检只做快速拒绝，命中通过的条目在各自独立事务内加行锁复核后再删」。
3. **数据库方言与事务锁规范**：优化批量查询与清理残留外键时，必须复用 `app/db/` 下现有并发与事务工具（如 `acquire_row_write_lock`），严禁在 `services/`、`repositories/` 中比较 `dialect.name` 或新增手写异常重试循环（遵守 `backend/tests/unit/test_db_adapter_layer.py` 门禁）。
4. **发布与回滚顺序**：首批建议 `WP1 + WP2` 同批部署后端，随后跑 `codegen:editor-api` 合入 `WP3` 前端与 `WP4` 性能/锁优化；`WP5` 待产品交互规则与历史版本降级测试落定后单独立项合入。
