# 用户文档

用户文档面向平台使用者、内容创作者和团队管理员。按“我现在要做什么”选择入口即可，不必顺序通读。

项目网站：[https://wp.llmxpm.com/](https://wp.llmxpm.com/)

## 从这里开始

| 目标 | 首选入口 | 之后可以阅读 |
| :--- | :--- | :--- |
| 了解概念并快速上手 | [用户快速上手](./getting-started.md) | [常用工作流](./workflows/README.md) |
| 直接体验公开环境 | [Demo 使用说明](./demo-guide.md) | [AI 协作创作指南](./ai/README.md) |
| 使用 AI 或外部 Agent | [AI 协作创作指南](./ai/README.md) | [命令行与外部 Agent (CLI)](./ai/cli-agent.md) |
| 遇到问题或查看设置 | [常见问题](./reference/faq.md) | [设置与管理](./reference/settings-and-admin.md) |

## 常用工作流

| 文档 | 内容 |
| :--- | :--- |
| [工作流总览](./workflows/README.md) | 按创作顺序串联的日常操作指南 |
| [用户与工作空间管理](./workflows/team-and-workspace.md) | 账号管理、初始密码修改、成员协作与资产隔离边界 |
| [项目与页面创作](./workflows/project-and-page.md) | 创建项目、可视化编辑、源码编辑、版本与双模协作 |
| [资源管理](./workflows/resources.md) | 图片、图标、音视频、字体、三维模型、DrawIO、Mermaid、图表、公式 |
| [主题、字体与样式](./workflows/design-system.md) | 主题库、字体注册、样式库和项目应用边界 |
| [组件管理](./workflows/components.md) | 工作空间组件草稿、发布版本、引用升级和离线包 |
| [自动放映与翻页配置](./workflows/slideshow.md) | 项目默认翻页模式、逐页覆盖、放映控制与能力边界 |
| [预览、演示与构建交付](./workflows/preview-build-export.md) | 实时预览、可视化编辑、全屏演讲、截图/PPTX 导出与构建直链 |

## AI 与外部 Agent

| 文档 | 内容 |
| :--- | :--- |
| [AI 协作创作指南](./ai/README.md) | 统一内容助手入口与使用原则 |
| [协作流程与提示词](./ai/workflow-and-prompts.md) | 适合的任务、提示词建议、协作节奏与示例 |
| [上下文注入、工具确认与边界](./ai/context-and-confirmation.md) | 上下文、确认、会话范围、图片附件、恢复与边界 |
| [模型接入与能力设置](./ai/model-settings.md) | 连接工作台、双域隔离、密钥复用与推理/预算说明 |
| [命令行与外部 Agent (CLI)](./ai/cli-agent.md) | 使用 `wp` CLI 在终端或配合 Cursor/Claude/Codex 创作 |

## 管理与参考

| 文档 | 内容 |
| :--- | :--- |
| [管理与参考总览](./reference/README.md) | 设置、FAQ、术语与边界入口 |
| [设置与管理](./reference/settings-and-admin.md) | 个人设置、平台管理与权限操作指南 |
| [常见问题](./reference/faq.md) | 登录、AI 设置、预览、构建、部署入口等常见问题 |
| [术语与当前限制](./reference/glossary-and-limits.md) | 核心术语、已落地能力、建设中事项与使用边界 |

## 自托管部署入口

| 文档 | 内容 |
| :--- | :--- |
| [部署指南总览](../deployment/README.md) | 按团队规模选择 Lite 轻量版或生产版 |
| [Lite 快速部署](../deployment/lite/README.md) | Docker、飞牛 fnOS、群晖 DSM 的 SQLite 单体部署与日常维护 |
| [生产部署指南](../deployment/production/README.md) | HTTPS、PostgreSQL/Redis、备份恢复与生产环境配置 |
