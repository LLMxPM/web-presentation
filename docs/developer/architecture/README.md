# 架构文档

架构文档说明平台目标、Backend / Editor / Runtime / Renderer 边界、核心数据模型、预览与构建链路、任务运行时契约和配置治理原则。

## 阅读顺序

| 文档 | 内容 |
| :--- | :--- |
| [平台架构总览](./overview.md) | 平台目标、控制面/数据面关系、模块职责和主流程 |
| [模块边界](./module-boundaries.md) | Backend、Editor、Runtime、Renderer 和 Infra 的修改边界 |
| [核心数据模型](./data-model.md) | 用户、工作空间、项目、页面、资产、AI 运行态和构建对象 |
| [预览与构建链路](./preview-and-build-flow.md) | 页面预览、组件预览、截图、项目构建流程与 Runtime 接入边界 |
| [认证与权限](./auth-and-permission.md) | 登录、工作空间隔离、Runtime 令牌和 AI 权限边界 |
| [统一任务运行时契约](./task-runtime-contract.md) | Worker/Lease/Attempt/Terminal 角色、字段与状态词汇、错误码族、恢复语义及任务模型映射 |
| [契约生成与队列观测](./contract-and-queue-observation.md) | API / previewSchema 生成与校验、队列快照 v2 及双入口 Top 操作契约矩阵 |
| [配置与环境变量治理](./config-governance.md) | 环境变量三分类、部署形态差异、配置解析优先级、热更新边界与密钥防线 |

## 使用建议

开发跨模块能力前先阅读[模块边界](./module-boundaries.md)。涉及预览、截图、构建或 Runtime Kit 时，同时阅读[预览与构建链路](./preview-and-build-flow.md)和[Runtime 开发文档](../runtime/README.md)。涉及部署模板、环境变量、密钥或新增配置项时，先读[配置与环境变量治理](./config-governance.md)。
