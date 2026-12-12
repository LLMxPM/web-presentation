# 工作空间协作交付记录

2026-12-12 · [原始规划](./README.md) · [使用指南](../../../user/workflows/team-and-workspace.md) · [成员接口与保存依据](../../reference/api-contracts.md#成员管理) · [发布条件](../../../deployment/release-checklist.md#工作空间协作)

## 实施批次

| 阶段 | 主仓提交 | 已交付 |
| --- | --- | --- |
| P0 | `d9509b6` | 操作矩阵、验收场景、五个独立账号与两个空间的隔离夹具 |
| P1 | `d6838e6` | 成员版本、个人最近访问、邀请收件箱、角色治理与审计、停用账号交接 |
| P2 | `257be7e` | 内部与 External API 动作、可见性、AI 上下文、跨空间移动限制 |
| P3 | `84ff271`、`dd16a03`、`ea2fc81` | 提交前复核、撤销任务、共享截图订阅、预览与构建票据、Runtime 换票缓存 |
| P4 | `c6f42b8`、`7f0d38e`、`d848243` | 内容版本、批量覆盖与依赖升级、冲突保稿、同名资源目标校验。独立 CLI 仓提交 `cda0f6e`、`1eeace2` |
| P5 | `053623b`、`6b6a1bb` | 空间筛选、站内邀请、变更记录、交接、只读工作台、变更提示和撤权清理 |

## 已采用的边界

- `WORKSPACE_COLLABORATION_ENABLED` 默认关闭。所有实例始终执行角色检查。启用后，同一实例内的已注册账号可以接受邀请。第一次接受后，内容覆盖需要版本依据。迁移依次为 `20261212_0100` 成员关系与审计、`20261212_0200` 截图订阅、`20261212_0300` 内容版本。
- [授权实现](../../architecture/auth-and-permission.md)以账号、空间和成员三个版本校验。异步任务在授权变更事务内按发起人或订阅关系撤销，并利用原有任务状态和租约阻止迟到结果。原方案提出的逐表新增完整权限快照没有采用。新增任务种类时需要一并接入撤销事务和写入复核。
- 只读成员使用独立浏览视图，复用原工作台链接。编辑者变为只读或被移除时，页面和组件把可提取的未保存输入交给布局供临时复制。浏览器刷新、换号及关闭后不恢复该草稿。保存冲突不会自动合并源码。个人 AI 会话与临时素材不随空间授权共享。
- 预览持有式票据绑定授权版本。Runtime 成员换票有 30 秒上限，已发送的数据、已下载的文件及浏览器已显示的内容不能撤回。

## 验证范围

[多账号集成测试](../../../../backend/tests/integration/test_workspace_collaboration.py)覆盖角色与令牌交集、邀请接受与重放、个人排序、移交、停用恢复、提交前撤权、共享截图、旧票据和页面冲突。[动作覆盖检查](../../../../backend/tests/unit/test_workspace_actions.py)验证内部内容路由分类及外部代表操作。[Runtime 换票测试](../../../../runtime/src/core/plugins/runtime-preview-service-token.test.ts)在模拟时钟下使用两个独立缓存，覆盖换票延迟、断网拒绝和同一产物不同票据。以下为分批验证结果，专项测试与门禁存在重叠。

| 验证命令或入口 | 结果 |
| --- | --- |
| `pnpm run test:backend:unit` | 1090 通过，1 条 httpx 弃用警告 |
| `pnpm run test:backend:integration` | 397 通过，9 跳过。新增关闭授权场景后单独复测协作和动作分类，共 10 通过 |
| `uv run --no-sync --project backend pytest -c backend/pyproject.toml` 分批选择 API、AI、资源及版本场景 | 初轮组合 433 通过，3 项失败位于 AI 和数据库约束测试，已修复并通过单元与集成门禁。资源及附件接口复测 95 通过，同名覆盖最后复测 3 通过 |
| `pnpm run test:backend:pg-claim` | 独立 PostgreSQL 实例，包含双库迁移，11 通过 |
| `pnpm run test:editor:gate` | 920 通过，类型检查和生产构建通过 |
| `pnpm run test:runtime:gate` | 1538 通过，3 跳过，检查和生产构建通过 |
| `pnpm run codegen:editor-api`、`pnpm run test:contracts:generated`、`pnpm run test:contracts:gateway` | 生成结果一致，真实 Nginx 网关回归通过 |
| `pnpm run test:contracts` | 160 通过，5 跳过，含仓库契约 |
| 独立 CLI 仓 `uv run --no-sync pytest -q --tb=short` | 237 通过 |
| `pnpm run test:contracts:compose-images` | 两次因 Docker Hub 连接或 30 秒超时退出 1。复用同一脚本的扫描与检查函数，将单次上限临时调到 90 秒，4 个镜像清单均通过。另用 `docker compose config` 验证 Lite 开关两种取值。未拉取或发布镜像 |

浏览器检查使用独立上下文和模拟接口，覆盖 1366 与 768 像素宽度、空工作台收件箱、所有者邀请、只读入口、键盘关闭和撤权清理。没有向实际账号发出邀请。

## 待发布验证

[验收矩阵](./delivery.md)仍用于 P6。尤其需要真实双账号浏览器与 CLI 联调、共享浏览器换号、交接与撤权对撞长任务、两个 Runtime 副本的断网和缓存计时、旧备份恢复、性能对比与回退演练。现有自动化尚未证明这些组合全部成立。试用前请按发布清单隔离环境和数据。
