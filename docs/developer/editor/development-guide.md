# Editor 结构约定与测试

Editor 代码应按视图、组件、组合式逻辑、状态和 API 请求层拆分，避免单个文件同时承担页面布局、请求、状态转换和业务规则。视觉与组件实现规范以仓库根目录 [`DESIGN.md`](../../../DESIGN.md) 为单一事实源。

## 1. 目录与分层约定

- **视图**：负责路由级页面结构和主要布局。复杂视图应把区域拆成子组件，把数据请求、状态派生和表单逻辑移到组合式逻辑或 store。
- **组件**：通用 UI 优先复用 `components/ui`，业务组件优先放在已有领域目录（如 `components/project`、`components/agent`）。新增组件应保持输入输出清晰，不直接依赖无关页面状态。
- **组合式逻辑**：封装表单状态、API 调用、轮询、确认流程和局部业务状态。跨页面共享逻辑应保持命名稳定，并配套测试。
- **API 请求层**：集中维护请求函数，返回结构与 Backend schema 对齐（优先使用 OpenAPI 生成类型）。Backend 契约变化时同步更新请求层、类型和测试。
- **状态管理**：按业务域组织，避免把临时 UI 状态、服务端事实源和派生状态混在同一对象中，减少刷新和会话恢复时的错位。

## 2. 测试命令

Editor 测试入口由根仓脚本统一承接：

```powershell
pnpm run test:editor
pnpm run test:editor:check
pnpm run test:editor:build
pnpm run test:editor:gate
```

- `test:editor`：执行 Editor Vitest。
- `test:editor:check`：执行 Editor 类型检查。
- `test:editor:build`：执行 Editor 生产构建。
- `test:editor:gate`：执行 `check + test + build`，用于前端质量门禁。

## 3. 补测范围

新增 API 调用、状态管理、AI 侧边栏交互、工具确认、预览 iframe 状态和构建入口时，应补充对应单元测试或组件测试。跨模块行为变化时，还要补充契约测试或 E2E smoke。
