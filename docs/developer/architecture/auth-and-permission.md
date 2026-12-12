# 认证与权限

认证与权限由 Backend 统一控制，Editor 和 Runtime 不应绕过 Backend 自行判断用户可见范围。

## 登录与会话

用户通过 Editor 登录，Backend 创建会话并通过 Cookie 维护登录态。本地开发时应避免混用 `localhost` 和 `127.0.0.1`，否则可能因 Cookie 站点不一致导致接口返回 `401`。

## 工作空间隔离

工作空间是用户资产和项目的隔离边界。所有项目、页面、资源、组件、主题、样式和 AI 会话都应在工作空间成员权限下访问。

## 成员授权与撤销

- [角色动作](../../../backend/app/services/workspace_access.py)由有效账号、空间状态和当前成员关系决定。`owner` 管理空间和删除内容，`member` 可创作和使用本人的 AI，`viewer` 只读和预览已保存内容。非所有者允许自行退出。平台管理员没有隐式内容权限。
- [业务动作](../../../backend/app/api/workspace_actions.py)和 External operation 分别登记。先按可见空间过滤再分页，详情和写入按真实对象再验。客户端的 `permissions` 仅用于界面。跨空间移动涉及已协作空间时返回 `409 WORKSPACE_MOVE_UNSUPPORTED`。
- 授权快照包含账号、空间、成员三个版本。受保护写入在提交前复核。成员关系、账号或空间变更与[在途任务撤销](../../../backend/app/services/workspace_revocation.py)在同一事务内生效，共享截图保留仍有效的订阅。重新加入、恢复和重新启用均不能恢复旧授权。
- 初次接受邀请记录 `collaboration_started_at`。后续覆盖写入按[接口基线](../reference/api-contracts.md#协作写入)检查。成员减少和关闭试用开关均不清除此时间。
- 关于试用开关、迁移和待验证边界，见[发布检查](../../deployment/release-checklist.md#工作空间协作)。

## Runtime 权限边界

Runtime 不直接面向用户鉴权。Backend 为预览、构建和诊断签发短期令牌，Runtime 校验令牌 audience 和有效期后才能读取上下文或执行任务。

## AI 权限边界

AI 上下文注入和工具调用都必须经过 Backend 权限校验。工具确认只代表用户同意某次操作，不代表绕过用户、工作空间或对象权限。

## 测试要求

认证、权限和工作空间隔离变化时，应补充 Backend API 测试和必要的 E2E smoke。跨模块行为变化时，还要更新契约测试。
