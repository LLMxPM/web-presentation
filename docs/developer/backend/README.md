# Backend 开发文档

Backend 是平台控制面，负责 API、权限、数据持久化、AI Agent、预览 artifact、构建任务、备份与产物托管。

## API 与基础层

| 文档 | 内容 |
| :--- | :--- |
| [API 分层与契约](./api-overview.md) | 路由、schema、service、repository 分层和接口变更规则 |
| [配置解析层](./config-resolution.md) | 三层配置优先级、防变砖机制、热替换与多副本约束 |
| [时间存储与展示](./time-handling.md) | UTC 存储、历史无时区值和 Editor 业务时区展示规则 |

## AI Agent 体系

| 文档 | 内容 |
| :--- | :--- |
| [AI Agent 运行态](./ai-agent.md) | 会话、run、HITL、诊断 CLI 和模型 trace |
| [AI 工具规格](./ai-tool-specs.md) | `tool_specs.py` 单一事实源和防漂移要求 |
| [AI 模型配置、协议与能力目录](./ai-model-configuration.md) | 聊天/生图隔离、同范围密钥复用、Models.dev 目录、预算与推理契约 |
| [AI 图片处理机制](./ai-image-handling.md) | 图片上传、模型水合、工具输出和历史持久化 |
| [AI 凭证密钥轮换与迁移](./ai-secret-rotation.md) | Fernet 密钥机制、安全检查与数据库凭证平滑重密迁移 |
| [成品文案质量评测](./content-authoring-quality.md) | 文案质量生效与验证边界、场景集和记录规范 |

## 任务队列与运行态

| 文档 | 内容 |
| :--- | :--- |
| [重资源队列与复用运行态](./resource-queues.md) | AI 页面变更、截图、Runtime 与 Chromium 的限流、恢复和排障 |
| [运行态存储适配器](./runtime-state-adapter.md) | Redis / `memory://` 契约、Lite 正式适配器边界与禁止事项 |

## 预览、渲染与备份

| 文档 | 内容 |
| :--- | :--- |
| [预览 artifact 与构建任务](./preview-artifacts.md) | 预览、截图、构建 snapshot 和产物托管 |
| [远程渲染服务](./remote-render-service.md) | Renderer 边界、调度、执行契约与修改入口 |
| [管理员备份契约](./application-backup.md) | 备份策略、恢复点、任务进度、维护窗口和离线恢复边界 |

## 排障

| 文档 | 内容 |
| :--- | :--- |
| [Backend 排障](./troubleshooting.md) | 数据库、Redis、Runtime、AI 和截图常见问题 |

## 修改原则

- 路由、模型、仓储和业务逻辑不要写进同一个文件。
- 新增接口前先明确路径、入参、出参、权限和错误语义。
- 涉及页面源码、组件源码和 previewSchema 导入时，必须经过 Backend 边界校验。
- AI 工具目录只以 `backend/app/ai/tool_specs.py` 为单一事实源。
