# 接口契约索引

本文档索引需要跨模块同步维护的接口契约。具体 API 细节以 Backend schema、Runtime 文档和契约测试为准。

## Editor 与 Backend

- 登录、会话和用户信息。
- 工作空间、项目、页面 CRUD，参见[成员管理](#成员管理)和[协作写入](#协作写入)。
- 资源、组件、主题、样式和字体注册。
- AI 会话、工具披露、工具确认和账户 AI 设置。
- 构建任务、截图和预览状态。

### 字体族与字体文件

字体按字体族（Family）管理，字体文件（Face）挂在字体族下：

- 字体族端点：`GET /workspaces/{id}/font-families`（分页，每项内嵌全部 face）、`PATCH /workspaces/{id}/font-families/{family_id}`（重命名，同工作空间内唯一）、`DELETE /workspaces/{id}/font-families/{family_id}`（仅限无 face 且未被主题绑定，否则 409）。
- Face 端点沿用 `/workspaces/{id}/fonts`：创建/更新请求使用 `family_name` 字符串（service 内 get-or-create 字体族），响应保留 `font_family`（由 family.name 派生）并新增 `family_id`。删除 face 后若字体族变空且未被主题绑定，级联删除空族。
- `font_weight` 允许单值（如 `400`）或可变字体范围（如 `100 900`，min<=max）；`font_style`、`font_display` 为受限枚举，写入前统一校验。
- 主题创建/更新的字体来源字段分为 `*_font_family_id`（绑定工作空间字体族）和互斥的 `*_font_preset`（内置预设）。标题、正文支持 `platform-sans` / `system-ui`，代码支持 `platform-mono` / `monospace`；未指定时使用跨端一致的平台预设。主题 `typography` 输出字体族名或预设 token，字体 Bundle 按工作空间字体族下发全部启用 face，Runtime 同时负责把平台 token 映射到固定内置字体。

## Runtime 与 Backend

- 预览上下文读取。
- 资源和配置包读取。
- build snapshot 拉取。
- 构建产物上传。
- JWKS、预览令牌、构建令牌和诊断令牌校验。

## AI 工具体系

- `/ai/agent-catalog`
- `/ai/agent-configs`
- 工具说明、参数 JSON Schema、调用示例和返回示例。

## 测试入口

跨模块契约变化时，优先补充或更新 `tests/contracts/`，再根据影响范围补 Backend、Editor、Runtime 或 E2E 测试。

## 成员管理

以下是 Cookie 登录下的 `/api` 接口，表中 `W` 代表 `/workspaces/{workspace_id}`。见[路由](../../../backend/app/api/routes/membership.py)、[请求与响应](../../../backend/app/schemas/membership.py)和[授权规则](../architecture/auth-and-permission.md)。空间详情含本人角色、权限、关系版本、成员数及开关状态。列表使用 `page`、`page_size` 和 `items/total`。

| 动作 | 接口 | 参数及约束 |
| --- | --- | --- |
| 查看在册成员 | `GET W/members` | 活跃空间成员可读，归档时仅所有者可查 |
| 核对收件人、发送 | `POST W/invitation-target`、`POST W/invitations` | 所有者按完整 `username` 核对，再传该名称、`expected_user_id`、`role=viewer或member`，成功返回 201 |
| 发件箱、撤回 | `GET W/invitations`、`DELETE W/invitations/{iid}` | 所有者管理待处理邀请 |
| 收件箱、接受、拒绝 | `GET /me/workspace-invitations`，对其 `/{iid}/accept` 或 `/{iid}/decline` 发起 POST | 仅指定收件人。接受返回空间详情，拒绝返回 204 |
| 变更角色 | `PATCH W/members/{uid}` | 所有者传 `role` 和 `expected_revision`，返回成员详情 |
| 移除、退出 | `DELETE W/members/{uid}`、`DELETE W/membership` | 查询参数 `expected_revision`。所有者不能直接退出 |
| 转让、审计 | `POST W/transfer-ownership`、`GET W/membership-events` | 所有者传 `target_user_id`、`owner_revision`、`target_revision`。接收方须为有效编辑者 |
| 停用账号交接 | `GET /admin/users/{uid}/owned-workspaces`、`POST /admin/workspaces/{workspace_id}/recover-ownership` | 仅平台管理员，转让参数外必传 `owner_user_id` 和 `reason`。原所有者移出，管理员不新增任何成员关系 |

新增授权关闭、无成员资格和角色不允许的动作分别返回 403 `COLLABORATION_DISABLED`、`WORKSPACE_ACCESS_DENIED`、`WORKSPACE_ACTION_DENIED`。过期邀请返回 410 `INVITATION_EXPIRED`，已处理、关系版本变化和归档空间分别返回 409 `INVITATION_CLOSED`、`MEMBERSHIP_CONFLICT`、`WORKSPACE_ARCHIVED`。接受重放仅在原加入关系和版本仍有效时返回成功。

## 协作写入

已协作空间的覆盖写请求必须带读取时的依据。服务端检查失败时保留本地稿并重新读取比较。缺少依据或版本落后可返回 409 `EDIT_BASE_REQUIRED` 或 `EDIT_CONFLICT`，具体入口另有既有校验码。结构必填字段缺失按 Schema 拒绝。不要自动套用最新版本重试。

| 目标 | 提交依据 |
| --- | --- |
| 页面 | 源码 `base_version_no`，元数据 `metadata_revision`，恢复历史同时核对两者 |
| 组件 | `draft_revision`。引用批量升级还须核对目标版本及受影响的页面版本、草稿版本 |
| 项目 | 配置和建议资源 `config_revision`，路由整树 `routes_revision` |
| 主题、样式、字体和资源 | 读取 `revision` 后以 `expected_revision` 提交。样式覆盖导入保留预检返回的目标及版本 |
| 同名文件 | 先按普通上传提交。409 `ASSET_NAME_CONFLICT` 的 `data` 带 `expected_asset_id` 与 `expected_revision`，确认后连同 `overwrite=true` 回传。按 ID 替换文件沿用 `expected_file_hash` |
