# Runtime 开发文档

本目录汇总 `runtime/` 运行时开发以及 Backend / Editor / Renderer 与 Runtime 之间当前生效的协议与契约。服务启动和测试入口见[本地开发指南](../getting-started.md)；Runtime 自身运行命令见 [`runtime/README.md`](../../../runtime/README.md)。

## 开发与页面创作

| 文档 | 内容 |
| :--- | :--- |
| [开发维护与配置模板边界](./workflow-and-architecture.md) | Runtime 开发测试流程、镜像部署与配置模板边界 |
| [页面添加指南](./page-creation-guide.md) | 页面源码、画布尺寸与本地开发流程 |
| [路由配置指南](./routes-config-guide.md) | fixture 路由与页面入口配置 |
| [主题系统使用指南](./theme-usage-guide.md) | 主题变量与页面样式 |
| [图标系统使用指南](./icon-system-guide.md) | 图标配置与页面引用 |
| [Vue 页面资源引用规范](./asset-usage-guide.md) | GLB Viewer、资源身份与页面引用入口 |

## Runtime Kit 与组件

| 文档 | 内容 |
| :--- | :--- |
| [Runtime Kit 契约与公开能力](./runtime-kit.md) | manifest 清单、导入门禁、命名规则与公开能力目录 |
| [组件开发、previewSchema 与源码校验](./component-development.md) | `previewSchema` 指南、契约与组件自动校验边界 |
| [内置组件参考](./built-in-components.md) | Connector 连接线与目录能力使用说明 |

## 预览、构建与导出

| 文档 | 内容 |
| :--- | :--- |
| [预览源站、artifact 与构建产物规格](./preview-and-build-spec.md) | 跨服务预览入口、票据 P/S、资源读取与构建产物规格 |
| [页面可视化编辑契约](./page-visual-edit.md) | 受限可视化编辑协议 v1、API 与循环实例定位 |
| [PPTX 导出 DOM 契约](./pptx-export-dom-contract.md) | 表格、媒体与连接线的显式导出属性、版本与识别优先级 |

## 放映、动画与音频

| 文档 | 内容 |
| :--- | :--- |
| [放映配置与运行时契约](./slideshow-contract.md) | schema 4 字段、默认值、翻页推进、双窗口与修改入口 |
| [页内动画与减少动态效果](./page-animation-guide.md) | 动效能力、静态基线、偏好适配与排查入口 |
| [Scene 开发调试](./scene-development.md) | `usePageScene.v1` 公开入口、控制台播放与预览接线 |
| [独立静态呈现](./static-presentation.md) | 静态声明、截图与导出就绪、不可呈现语义 |
| [音频资源、旁白与 cue 契约](./audio-contract.md) | `AssetAudio.v1`、`AudioBus`、项目音量、cue 与修改入口 |
