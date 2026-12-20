# Runtime 开发维护与配置模板边界

---

## 开发与维护流程

`runtime/` 是主仓库的原生演示文稿与页面运行时服务（基于 Vue 3 + Vite）。负责画布呈现、页面切换、组件预览、画布缩放、诊断入口、导出与构建执行。真实 Chromium 截图和页面诊断由独立 Renderer 执行。

### 开发与测试流程

1. 在 `runtime/` 目录下进行功能开发或样式调整。
2. 运行 Runtime 自身测试：
   ```powershell
   pnpm run test:runtime
   ```
3. 执行 Runtime 完整质量门禁（类型检查 + 单元测试 + 生产构建）：
   ```powershell
   pnpm run test:runtime:gate
   ```
4. 若改动涉及 Runtime Kit 公开能力或清单（`runtime/src/runtime-kit/manifest/runtime-kit.manifest.json`），运行根仓契约测试确保与 Backend 校验规则对齐：
   ```powershell
   pnpm run test:contracts
   ```

### 镜像与部署

- **单容器部署**：`deploy/docker/Dockerfile.lite` 会直接复制 `runtime/` 目录源码与依赖并打包进单容器镜像；
- **微服务部署**：`runtime/Dockerfile` 提供了独立的 Runtime 容器镜像定义，由平台 Docker Compose 或集群调度。

### 文档联动

Runtime 接口、环境变量、manifest、构建产物或功能能力变化时，需要同步更新：
- [`runtime/src/runtime-kit/manifest/runtime-kit.manifest.json`](../../../runtime/src/runtime-kit/manifest/runtime-kit.manifest.json)
- [`docs/developer/runtime/`](./README.md) 业务组件与能力文档
- 本目录下的相关契约说明

---

## 配置模板边界

Backend 和 Runtime 都有配置模板，但职责不同。

### Backend 配置模板

Backend 默认项目配置模板由 `backend/app/config_templates/` 自身维护。Backend 运行时代码不应直接读取 `runtime/public/config/`。

### Runtime fixture 配置

Runtime 自带的 `public/config/*.config.yaml` 仅作为 Runtime 独立运行和本地 fixture 使用，不是根仓 Backend 的运行时配置来源。

### 根仓契约测试

根仓契约测试只约束两侧模板入口和必要结构，避免 Backend 与 Runtime 因模板字段漂移导致预览或构建失败。

### 变更要求

项目配置结构变化时，需要同步 Backend 模板、Runtime fixture、契约测试和相关文档。
