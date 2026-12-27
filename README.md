# web-presentation

简体中文 | [English](./README.en.md)

`web-presentation` 是一个面向 AI 的演示文稿创作平台，用于创作 PPT、图文卡片、专题报告页、数据解读页等视觉化内容。平台把页面内容代码化，把资源、组件、主题和样式沉淀为可复用资产，再通过 Vue、Vite 和 Runtime 预览链路提供快速反馈，让 AI 更适合参与内容生成、结构调整、样式改写和多场景复用。

[官网](https://wp.llmxpm.com/) · [案例展示](https://wp.llmxpm.com/showcases.html) · [用户文档](https://wp.llmxpm.com/docs/user/)

![平台架构图：Editor、Backend、Runtime 与 Renderer 的协作关系](./docs/assets/平台架构.svg)

## 产品特点

- **自定义风格**：可以配置 Logo、字体、配色、页面比例等多维度样式，实现组织、企业特定的风格和布局要求。
- **风格稳定**：通过组件复用和样式约定，能够稳定输出固定风格的演示文稿。
- **模型要求低**：可自定义模型，DeepSeek V4 Flash 级别的模型就能跑出可用效果，DeepSeek V4 Pro 级别的模型即可跑出不错的效果。
- **成本低廉**：10 页 PPT 可在 `1元` 内完成创作。

## 核心能力

- **AI 原生创作**：页面内容以代码和结构化配置表达，工作空间级内容助手通过固定通用工具在同一工作空间跨项目查询和修改业务对象，每次写入校验权限并按需触发确认。
- **页面布局检测**：基于真实 DOM 对超高、换行、堆叠等 AI 常见布局错误提供自动检测工具，支持 AI 自主修复；页面创建和源码编辑可在同一次诊断中附带截图。
- **资产抽象复用**：工作空间沉淀资源、组件、主题、样式、字体、音频与三维 GLB 模型，支持 PPT、图文卡片、报告页、展示页等不同内容形态复用同一套基础资产。
- **Scene 页内编排与放映音频**：页面通过公开 `usePageScene.v1` 声明多条视觉序列与异步任务（覆盖数字变化、打字机、SVG 描边、粒子与三维模型片段），只正向播放并按实际完成聚合；schema 4 放映配置（手动 / 定时 / 本页完成后翻页）、Presenter v5 双窗口同步、旁白与 `AudioBus` 音效用于正式放映，截图、PDF/PPTX 与打印走独立静态呈现。详见 [Scene 开发调试](./docs/developer/runtime/scene-development.md)。
- **受限可视化编辑**：在页面渲染结果旁查看 Vue 容器层级，以表单方式修改静态文本、组件参数和受控 Tailwind 样式。
- **快速可视反馈与交付**：Runtime 基于 Vue 与 Vite 加载页面、组件和配置包，为 Editor 提供 iframe 预览、远程 Chromium 截图、可编辑 PPTX 导出与生产静态构建。
- **工作空间协作**：支持站内邀请、只读审阅、共同编辑、所有权移交与保存版本并发校验。新增授权默认关闭，启用前请先阅读[用户与工作空间管理](./docs/user/workflows/team-and-workspace.md)。
- **隔离式视觉工具与开放模型接入**：通过无历史的单次图片理解工具与持久化图片生成任务处理视觉素材，生成结果自动进入工作空间资源库；聊天模型目录由 Models.dev 同步并允许自定义 OpenAI-compatible 连接，图片生成使用独立供应商与凭证。
- **平台备份与恢复**：在「设置与管理 → 平台管理 → 备份与恢复」单独保存恢复密钥，单进程部署支持独立备份和轻量回滚点。独立备份默认保存数据库、原始素材和 AI 附件。轻量回滚默认沿用当前对象存储。飞牛重装接管旧仓库后，可在恢复时明确选择已登记的原对象目录。标准 Lite 支持管理页恢复、原子切换与自动回退。飞牛应用将本地对象与加密仓库分开放在应用共享目录。详见[应用备份指南](./docs/deployment/operations/application-backup.md)。
- **私有化交付**：提供 SQLite Lite 单容器镜像与多服务 Docker Compose 模板，便于团队掌控数据、模型凭证和发布流程。

## 产品定位

现有 PPT 制作 skill 已经覆盖了几条典型路径，证明了 AI 很适合处理演示文稿中的内容组织、视觉生成和代码化表达。

| 方向 | 典型产物 | 主要优势 | 常见边界 |
| :--- | :--- | :--- | :--- |
| HTML deck skill | 单文件 HTML 演示页 | 风格稳定、轻交付、适合演讲和封面/配图扩展 | 更偏单次文件生成，团队资产、权限、版本和引用关系通常不进入系统模型 |
| 原生 PPTX skill | 可逐元素编辑的 `.pptx` | 保留 PowerPoint 文本、形状、图表、动画和模板复刻能力 | 重点在最终 PPTX 质量，运行时能力和跨项目资产复用不是核心 |
| 前端 slides skill | 零依赖 HTML / Web Slides | 浏览器预览、视觉风格探索、响应式和动效表现强 | 多以本地工作流为中心，项目上下文和组件资产沉淀有限 |
| `web-presentation` | 平台化页面、组件、资源与构建产物 | 工作空间资产管理、上下文注入、Runtime 预览构建、多用户隔离和私有化部署 | 更适合长期项目和团队资产沉淀，不是追求一次性生成单个文件的最短路径 |

`web-presentation` 的定位不同：它不是一次性的 PPT 生成 skill，也不是单纯的 HTML-to-PPTX 转换链路，而是**面向 AI 的演示文稿创作平台**。平台把资源、组件、主题、样式和字体抽象为工作空间资产，把页面内容代码化，让不同项目、不同风格、不同内容类型的演示资产可以持续沉淀和复用。

## 产品组成

| 模块 | 面向用户的角色 | 说明 |
| :--- | :--- | :--- |
| Editor | 创作工作台 | 管理工作空间、项目、页面、组件、资源、主题和样式，并提供代码编辑、受限可视化编辑、AI 侧边栏和实时预览 |
| Backend | 平台控制面 | 负责用户、权限、工作空间、项目、页面、资源、组件、主题、样式、AI、渲染请求调度与结果提交 |
| Runtime | 预览与构建引擎 | 基于 Vue/Vite 渲染页面和组件，承接预览、截图宿主协议、诊断和发布构建 |
| Renderer | 远程渲染执行服务 | 独立单槽异步 Playwright 服务，执行截图、页面诊断与组件诊断 |
| Infra | 部署与运行环境 | 提供 Docker 镜像、compose 模板、发布流程和运行时依赖约束 |
| CLI | 命令行与 Agent Skill | 独立仓库 [web-presentation-cli](https://github.com/LLMxPM/web-presentation-cli) 提供官方 `wp` CLI、专用 API Client 和配套 Skill |
| MCP | 远程 MCP 服务 | 独立仓库 [web-presentation-mcp](https://github.com/LLMxPM/web-presentation-mcp) 提供标准 MCP 协议支持（待完成状态） |

详细架构、模块边界和本地开发流程见官网[开发文档](https://wp.llmxpm.com/docs/developer/)。

## 案例展示

![案例展示](./docs/assets/案例.png)

预览链接：[案例展示](https://wp.llmxpm.com/showcases.html)

案例基本是用 DeepSeek V4 Pro / Mimo v2.5 Pro 跑出来的，成本均不高于 1 元。

## 在线 Demo

访问[公开 Demo](https://wp-demo.inputloom.com)；体验账号和 AI 设置说明见官网的 [Demo 使用指南](https://wp.llmxpm.com/docs/user/demo-guide.html)。

## 快速部署

个人或小团队推荐使用 **SQLite Lite** 版：单个容器内置 Backend、Editor、Runtime、Renderer（含 Chromium）和 Gateway，使用 SQLite 与进程内运行态存储。首次启动会自动生成管理员密码和加密密钥。

安装 Docker 后，确保本机 `8080` 端口可用，执行：

```bash
docker run -d \
  --name web-presentation \
  --restart unless-stopped \
  -p 8080:80 \
  -v web-presentation-lite-data:/app/backend/data \
  -v web-presentation-lite-backups:/app/backups \
  llmxpm/web-presentation:sqlite-lite

docker logs web-presentation
```

服务启动后访问 `http://127.0.0.1:8080`，使用账号 `admin` 和首次启动日志中的随机密码登录。数据库、上传资源、截图、构建产物及持久化密钥保存在 `web-presentation-lite-data`，加密应用备份保存在 `web-presentation-lite-backups`；升级或迁移时请保留并备份这两个卷。

局域网或域名访问可使用仓库中的 [Compose 模板](./deploy/compose/compose.sqlite-lite.yml)，将 `BACKEND_PUBLIC_BASE_URL`、`RUNTIME_PUBLIC_BASE_URL` 和 `CORS_ORIGINS` 改为实际访问地址。默认启用预览主机名隔离；受信私有部署可设 `PREVIEW_ORIGIN_ISOLATION_ENABLED=false` 使用[无域名的单 IP 入口](./docs/deployment/lite/README.md#局域网单-ip-访问无域名)，此时用户代码共享业务源站权限。

飞牛 NAS 用户可按[飞牛 fnOS 部署指南](./docs/deployment/lite/fnos.md)使用应用中心或 Docker 管理器。应用包仅发布 IPv4 端口，默认使用独立预览地址。受信私有部署可选择共用一个局域网地址或 HTTPS 域名，预览代码将共享工作台登录权限。使用外部模型前请阅读[飞牛版用户协议与隐私政策](./deploy/fnos/web-presentation/app/docker/fnos-privacy.html)。

## 文档导航

| 文档 | 内容 |
| :--- | :--- |
| [用户文档](https://wp.llmxpm.com/docs/user/) | 快速上手、AI 协作、资产管理与交付 |
| [快速部署](https://wp.llmxpm.com/docs/deployment/lite/) | Docker、飞牛 fnOS、群晖 DSM 单容器 Lite 部署 |
| [部署指南](https://wp.llmxpm.com/docs/deployment/) | 部署选型、生产 Compose、环境配置、备份、升级与排障 |
| [开发文档](https://wp.llmxpm.com/docs/developer/) | 本地开发、架构、API 契约、Runtime 与测试 |
| [放映配置与运行时契约](./docs/developer/runtime/slideshow-contract.md) | 现行放映配置、播放行为与代码入口 |

## 仓库结构

```text
web-presentation/
├── backend/                 # Backend 控制面服务
├── editor/                  # Editor 创作工作台
├── runtime/                 # 演示文稿/页面运行时服务（Vue 3 + Vite）
├── renderer/                # 远程无头 Chromium 渲染服务
├── packages/                # 跨服务共享契约库
├── tests/                   # 根仓契约测试与 E2E smoke
├── docs/                    # 用户文档、部署指南、开发文档和图片资源
├── scripts/                 # 本地开发、测试调度与契约校验脚本
└── deploy/                  # Compose 模板、Dockerfile 与备份恢复脚本
```

## License

当前仓库顶层内容采用 Apache License 2.0，见 [LICENSE](./LICENSE)。

`runtime/` 包含平台原生演示运行时服务，遵循其目录下声明的 GNU Affero General Public License v3.0 许可证，见 [runtime/LICENSE](./runtime/LICENSE)。

外部 Agent 接入代码由同级独立仓库承载：[web-presentation-cli](https://github.com/LLMxPM/web-presentation-cli)（官方 `wp` CLI、专用 API Client 与 Skill）与 [web-presentation-mcp](https://github.com/LLMxPM/web-presentation-mcp)（MCP 服务，待完成状态），主仓库仅保留平台 API、架构和集成文档。
