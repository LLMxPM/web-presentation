# 文档中心

`docs/` 按阅读对象和维护职责分为三个对外发布分区：**用户文档**、**部署文档**、**开发文档**，以及图片资源 `assets/`。未实施规划与发布检查清单维护在 `docs/plans/`，历史治理归档维护在 `docs/archive/`（两者不随文档站公开发布）。

## 用户文档

| 文档 | 内容 |
| :--- | :--- |
| [用户文档入口](./user/README.md) | 用户文档总览与快速导航 |
| [用户快速上手](./user/getting-started.md) | 核心概念、平台组成与从登录到交付的上手步骤 |
| [Demo 使用说明](./user/demo-guide.md) | 公开 Demo 地址、体验账号、CLI 接入与 AI 设置注意 |
| [常用工作流](./user/workflows/README.md) | 工作空间、项目与页面、资源、设计系统、组件、放映与构建交付 |
| [AI 协作创作指南](./user/ai/README.md) | 提示词、上下文注入、工具确认、模型接入与命令行外部 Agent (CLI) |
| [管理与参考](./user/reference/README.md) | 设置与管理、常见问题、术语表与当前限制 |

## 部署文档

| 文档 | 内容 |
| :--- | :--- |
| [部署指南入口](./deployment/README.md) | Lite 与生产拓扑选型及完整导航 |
| [Lite 快速部署](./deployment/lite/README.md) | Docker、飞牛 fnOS、群晖 DSM 单容器部署、维护与适用规模 |
| [生产部署指南](./deployment/production/README.md) | Compose 拓扑、环境变量、多副本、兼容窗口、执行隔离与 CI/CD |
| [运维操作总览](./deployment/operations/README.md) | 应用备份、手动灾备、升级回滚与部署排障 |

## 开发文档

| 文档 | 内容 |
| :--- | :--- |
| [开发文档入口](./developer/README.md) | 按任务与按功能查现行架构、契约与指南 |
| [本地开发指南](./developer/getting-started.md) | 本地依赖、启动方式、测试数据与 Git LFS 大文件管理 |
| [架构文档](./developer/architecture/README.md) | 平台总览、模块边界、数据模型、预览构建链路、任务契约与配置治理 |
| [Backend 开发文档](./developer/backend/README.md) | API、AI Agent、工具规格、队列运行态、渲染、备份与排障 |
| [Editor 开发文档](./developer/editor/README.md) | 结构约定与测试、AI 侧边栏与系统设置管理中心 |
| [Runtime 开发文档](./developer/runtime/README.md) | 页面创作、Runtime Kit、组件、可视化编辑、导出、放映与音频契约 |
| [测试文档](./developer/testing/README.md) | 测试分层、命令、契约测试、E2E smoke 与 Docker 演练 |
| [参考资料](./developer/reference/README.md) | 开发约定与术语、API 契约、External API v1、CLI/MCP 边界与模板包 |

## 图片资源

`docs/assets/` 存放文档配图、截图和占位图。正式截图替换占位图时，优先沿用已有文件名，减少文档链接变更。
