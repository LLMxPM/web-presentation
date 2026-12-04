# Editor 开发文档

Editor 是面向用户的创作工作台，负责登录、工作空间、项目、页面、组件、资源、主题、样式、AI 侧边栏、账户 AI 设置、预览 iframe 和构建入口。

## 文档导航

| 文档 | 内容 |
| :--- | :--- |
| [前端结构约定](./structure.md) | 视图、组件、组合式逻辑、状态和 API 层拆分 |
| [放映接入与配置契约](../runtime-integration/slideshow/README.md) | 已实现的项目放映表单、逐页覆盖、预览入口和类型联动 |
| [UI 设计系统建设方案](../projects/editor-ui-design-system.md) | 进行中的组件与页面迁移计划；当前必须遵循下方 `DESIGN.md` |
| [项目级界面设计规范](../../../DESIGN.md) | 当前生效的 Token、标题栏、滚动、分栏、定位、组件使用和视觉验收规则 |
| [AI 侧边栏](./ai-sidebar.md) | 工具说明展示、会话恢复、HITL 确认和上下文 |
| [Editor 测试](./testing.md) | 类型检查、Vitest 和前端质量门禁 |

## 修改原则

- 新增能力时优先复用已有 UI 组件和交互模式。
- API 请求层不要散落在视图组件里。
- 账户 AI 设置页要展示完整工具说明和只读契约信息。
- 账户 AI「模型连接」页采用「核心能力用途 + 连接与模型树形工作台」同页协同结构（`AiModelWorkspacePanel`）。Chat 与图片配置在后端保持独立表与接口，前端向导统一编排连接创建、同范围安全复用密钥（禁止个人引用全局连接及自定义 OpenAI-compatible）、批量启用模型及默认用途绑定；有效预算与可选推理档位直接消费后端下发的 `effective_budget` 与 `reasoning_choices`，前端不再重复计算。
- 预览 iframe 只呈现 Runtime 结果，不承载 Runtime 内部逻辑。
