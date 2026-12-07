# Runtime 开发文档

本目录面向在 `runtime/` 中开发页面、组件和 Runtime Kit 能力的维护者。服务启动和测试入口见[本地开发指南](../getting-started.md)；Backend、Renderer 与 Runtime 之间的协议见[Runtime 接入文档](../runtime-integration/README.md)。

## 页面与公共能力

| 文档 | 内容 |
| :--- | :--- |
| [页面添加指南](./page-creation-guide.md) | 页面源码、画布与本地开发流程 |
| [页内动画与减少动态效果](./page-animation-guide.md) | 动效能力、静态基线、偏好适配、排查与模型提示入口 |
| [独立静态呈现](./static-presentation.md) | 页面静态声明、截图与导出就绪、不可呈现语义 |
| [Scene 开发调试](./scene-development.md) | usePageScene.v1 公开入口、控制台播放、正式放映与预览接线 |
| [路由配置指南](./routes-config-guide.md) | fixture 路由与页面入口配置 |
| [主题系统使用指南](./theme-usage-guide.md) | 主题变量与页面样式 |
| [图标系统使用指南](./icon-system-guide.md) | 图标配置与页面引用 |
| [Runtime Kit 能力说明](./runtime-kit-capabilities.md) | 公开能力目录、版本和使用边界 |

## 组件

| 文档 | 内容 |
| :--- | :--- |
| [组件预览 previewSchema 指南](./components/component-preview-schema-guide.md) | 组件预览输入与场景 |
| [Connector 连接线组件](./components/connector.md) | DOM 连线能力和约束 |
| [目录能力使用说明](./components/table-of-contents-guide.md) | 演示文稿目录组件 |

## 预览与 Runtime 内部接入

| 文档 | 内容 |
| :--- | :--- |
| [预览源站与 artifact 接入](../runtime-integration/preview/README.md) | 跨服务预览入口、票据、资源读取和运行时边界 |
| [放映运行时接入](../runtime-integration/slideshow/README.md) | 翻页推进、Scene 完成聚合、双窗口、静态上下文和代码入口 |
| [页内动画历史记录](../../archive/developer-work-2026-12/motion/README.md) | 旧页内时间轴的规划与验收记录；现行编排见 [Scene 开发调试](./scene-development.md) |
| [Vue 页面资源引用规范](./integration/asset-usage-guide.md) | 资源 URL 与特殊格式渲染 |
| [三维资源引用规范](./integration/asset-usage-guide.md) | GLB Viewer、资源身份和页面引用入口；后续阶段见[专题工作](../../archive/developer-work-2026-12/threejs-resource-implementation-plan.md) |
| [PPTX 导出 DOM 契约](./integration/pptx-export-dom-contract.md) | 表格、媒体与连接线的显式导出属性、版本约定与识别优先级 |
| [PPTX 导出升级专题](../../archive/developer-work-2026-12/pptx-export-upgrade-plan.md) | 分阶段工作包、视觉映射与产物验收；现行 DOM 属性以契约为准 |

Runtime 服务自身的运行命令与目录概览见 [runtime/README.md](../../../runtime/README.md)。
