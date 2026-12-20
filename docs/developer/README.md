# 开发文档

本目录面向维护 `web-presentation` 的开发者，仅收录**当前生效**的架构、模块契约、开发与测试指南。未实施的规划方案、待验证事项与发布检查清单维护在仓库 `docs/plans/`，历史治理归档维护在 `docs/archive/`。

## 从哪里开始

| 要做的事 | 入口 |
| :--- | :--- |
| 准备本地环境与 LFS 大文件 | [本地开发指南](./getting-started.md)、[测试文档](./testing/README.md)；服务通常已运行，先按 `dev-start-test` 探测 |
| 理解系统边界与配置治理 | [架构总览](./architecture/README.md)、[模块边界](./architecture/module-boundaries.md)、[配置与环境变量治理](./architecture/config-governance.md) |
| 修改 Backend | [Backend 开发文档](./backend/README.md)、[参考资料](./reference/README.md) |
| 修改 Editor | [Editor 开发文档](./editor/README.md)、[项目级设计规范](../../DESIGN.md) |
| 修改 Runtime、页面或契约 | [Runtime 开发文档](./runtime/README.md) |
| 修改 Renderer | [Renderer 开发说明](../../renderer/README.md)、[远程渲染服务](./backend/remote-render-service.md) |
| 修改外部 Agent 接口（CLI / MCP） | [External API v1](./reference/external-agent-api.md)、[外部接入边界](./reference/external-integrations.md) |
| 部署或运维 | [部署指南](../deployment/README.md) |

## 按功能查现行文档

| 功能 | 入口 |
| :--- | :--- |
| 放映配置、媒体和演讲者模式 | [放映配置与运行时契约](./runtime/slideshow-contract.md) |
| 页内编排与静态呈现 | [页内动画指南](./runtime/page-animation-guide.md)、[Scene 开发调试](./runtime/scene-development.md)、[独立静态呈现](./runtime/static-presentation.md) |
| 音频资源、旁白与 cue | [音频资源、旁白与 cue 契约](./runtime/audio-contract.md) |
| 页面源码、Runtime Kit 和预览构建 | [Runtime Kit 契约与能力](./runtime/runtime-kit.md)、[预览源站与构建产物规格](./runtime/preview-and-build-spec.md) |
| 组件开发与页面可视化编辑 | [组件开发与源码校验](./runtime/component-development.md)、[页面可视化编辑契约](./runtime/page-visual-edit.md) |
| 工作空间资源、三维模型与 PPTX 导出 | [Vue 页面资源引用规范](./runtime/asset-usage-guide.md)、[PPTX 导出 DOM 契约](./runtime/pptx-export-dom-contract.md) |

## 维护规则

- 开发者修改代码需要依据的字段、边界和操作步骤，保留在模块文档或契约中。
- 用户理解路径写入 `docs/user/`，部署与运维事项写入 `docs/deployment/`，待实施规划与发布检查写入 `docs/plans/`。
- 测试选择和环境排障优先维护 `.agents/skills/dev-start-test/`。
- MCP 整体不在当前交付范围；本仓只维护它依赖的 External API v1 契约和边界说明。
