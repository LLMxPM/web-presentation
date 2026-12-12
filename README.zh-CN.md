# web-presentation

[English](./README.md) | 简体中文

`web-presentation` 是一个面向 AI 的演示文稿创作平台，用于创作 PPT、图文卡片、专题报告页、数据解读页等视觉化内容。平台把页面内容代码化，把资源、组件、主题和样式沉淀为可复用资产，再通过 Vue、Vite 和 Runtime 预览链路提供快速反馈，让 AI 更适合参与内容生成、结构调整、样式改写和多场景复用。

[官网](https://wp.llmxpm.com/) · [案例展示](https://wp.llmxpm.com/showcases.html) · [用户文档](https://wp.llmxpm.com/docs/user/)

![平台架构图：Editor、Backend、Runtime 与 Renderer 的协作关系](./docs/assets/平台架构.svg)

## 产品特点

- **自定义风格**：可以配置 Logo、字体、配色、页面比例等多维度样式，实现组织、企业特定的风格和布局要求。
- **风格稳定**：通过组件复用和样式约定，能够稳定输出固定风格的演示文稿。
- **模型要求低**: 可自定义模型，deepseek-V4-flash级别的模型就能跑出可用效果，deepseek-V4-pro级别的模型即可跑出不错的效果。
- **成本低廉**：10 页 PPT 可在 `1元` 内完成创作。

## 核心能力

[工作空间协作](docs/user/workflows/team-and-workspace.md)支持站内邀请、只读审阅、共同编辑和所有权移交。成员可以读取整个空间的源码和历史。多人按保存版本协作，发生冲突时可保留本地修改。新增授权默认关闭，试用前请查看[部署检查](docs/deployment/release-checklist.md#工作空间协作)。

- **AI 原生创作**：页面内容以代码和结构化配置表达，内容助手通过固定通用工具在同一工作空间跨项目查询和修改业务对象。
- **页面布局检测**：基于真实DOM，对超高、换行、堆叠等AI常见布局错误，提供自动检测工具，AI自主修复。
- **资产抽象复用**：工作空间沉淀资源、组件、主题、样式和字体，支持 PPT、图文卡片、报告页、展示页等不同内容形态复用同一套基础资产。
- **快速可视反馈**：Runtime 基于 Vue 与 Vite 加载页面、组件和配置包，为 Editor 提供 iframe 预览、截图预览、组件预览和构建能力。
- **放映音频**：工作空间音频资源可用于页面旁白和项目 cue，并可在 Editor 设置音效绑定与音量；旁白和 cue 已默认开放。
- **Scene 页内编排**：页面通过公开 `usePageScene.v1` 声明多条视觉序列与异步任务，覆盖数字变化、打字机、SVG 描边、DOM/CSS/Canvas 粒子与三维模型片段，只正向播放并按实际完成聚合，放映可配置在本页完成后翻页；旧页内时间轴与采样链已整链删除，截图、PDF/PPTX 与打印走独立静态呈现。完整实机验收待 C3。
- **受限可视化编辑**：在页面渲染结果旁查看 Vue 容器层级，以表单方式修改静态文本、组件参数和受控 Tailwind 样式。
- **上下文隔离与注入**：Backend 为 AI 构造当前项目、页面、组件和资源的必要上下文，让 AI 聚焦具体创作，不需要关心 Runtime 内部实现。
- **工作空间级内容助手**：无需为不同项目切换会话；会话固定工作空间，每个 Run 固化本轮焦点和项目工作集，项目、页面、组件、资源、主题和样式均显式指定目标并逐次校验权限。
- **隔离式视觉工具**：内容助手通过无历史的单次图片理解工具与持久化图片生成任务处理视觉素材；内容模型只接收附件引用，生成结果自动进入工作空间资源库。
- **平台化管理**：支持多用户、工作空间、项目、页面、组件、资源、主题、样式、AI 设置和构建产物的集中管理。
- **平台备份与恢复**。单进程部署可手动或定时备份 SQLite 或 PostgreSQL 数据库及本地或 S3 文件。恢复点加密保存在独立目录或挂载的 NAS，支持校验和离线恢复。详见[应用备份指南](./docs/deployment/operations/application-backup.md)。
- **开放模型接入**：聊天模型目录由 Models.dev 同步并允许自定义 OpenAI-compatible 连接；图片生成使用独立供应商、凭证和模型能力配置。
- **私有化交付**：轻量单容器、平台镜像、Runtime 镜像和 compose 模板支持在自有环境中部署，便于团队控制数据、模型凭证和发布流程。

## 产品定位

现有 PPT 制作 skill 已经覆盖了几条典型路径，证明了 AI 很适合处理演示文稿中的内容组织、视觉生成和代码化表达。

| 方向 | 典型产物 | 主要优势 | 常见边界 |
| :--- | :--- | :--- | :--- |
| HTML deck skill | 单文件 HTML 演示页 | 风格稳定、轻交付、适合演讲和封面/配图扩展 | 更偏单次文件生成，团队资产、权限、版本和引用关系通常不进入系统模型 |
| 原生 PPTX skill | 可逐元素编辑的 `.pptx` | 保留 PowerPoint 文本、形状、图表、动画和模板复刻能力 | 重点在最终 PPTX 质量，运行时能力和跨项目资产复用不是核心 |
| 前端 slides skill | 零依赖 HTML / Web Slides | 浏览器预览、视觉风格探索、响应式和动效表现强 | 多以本地工作流为中心，项目上下文和组件资产沉淀有限 |
| `web-presentation` | 平台化页面、组件、资源与构建产物 | 工作空间资产管理、上下文注入、Runtime 预览构建、多用户隔离和私有化部署 | 更适合长期项目和团队资产沉淀，不是追求一次性生成单个文件的最短路径 |

`web-presentation` 的定位不同：它不是一次性的 PPT 生成 skill，也不是单纯的 HTML-to-PPTX 转换链路，而是面向 AI 的演示文稿创作平台。平台把资源、组件、主题、样式和字体抽象为工作空间资产，把页面内容代码化，让不同项目、不同风格、不同内容类型的演示资产可以持续沉淀和复用。AI 看到的是经过隔离和注入的项目上下文、页面上下文、资源清单、组件能力和样式约束；Runtime 负责承载 Vue/Vite 预览、构建、资源加载和基础能力，既利用前端框架的表达力，又避免运行环境细节干扰 AI 的创作任务。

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

案例基本是用Deepseek-v4-pro / mimo-v2.5-pro 跑出来的，成本均不高于1元。

## 在线 Demo

访问[公开 Demo](https://wp-demo.inputloom.com)；体验账号和 AI 设置说明见官网的 [Demo 使用指南](https://wp.llmxpm.com/docs/user/demo-guide.html)。

## 快速部署

个人或小团队推荐使用 SQLite Lite 版：单个容器内置 Backend、Editor、Runtime、Renderer（含 Chromium）和 Gateway，使用 SQLite 与进程内运行态存储。首次启动会自动生成管理员密码和加密密钥。

安装 Docker 后，确保本机 `8080` 端口可用，执行：

```bash
docker run -d \
  --name web-presentation \
  --restart unless-stopped \
  -p 8080:80 \
  -v web-presentation-lite-data:/app/backend/data \
  llmxpm/web-presentation:sqlite-lite

docker logs web-presentation
```

服务启动后访问 `http://127.0.0.1:8080`，使用账号 `admin` 和首次启动日志中的随机密码登录。数据库、上传资源、截图、构建产物及持久化密钥保存在 `web-presentation-lite-data` 数据卷中，升级或迁移时请保留并备份该卷。

局域网或域名访问可使用仓库中的 [Compose 模板](./deploy/compose/compose.sqlite-lite.yml)，将 `BACKEND_PUBLIC_BASE_URL`、`RUNTIME_PUBLIC_BASE_URL` 和 `CORS_ORIGINS` 改为实际访问地址。默认启用预览主机名隔离；受信私有部署可设 `PREVIEW_ORIGIN_ISOLATION_ENABLED=false` 使用[无域名的单 IP 入口](./docs/deployment/lite/README.md#局域网单-ip-访问无域名)，此时用户代码共享业务源站权限。Docker Compose、飞牛 fnOS、群晖的详细步骤见官网[快速部署](https://wp.llmxpm.com/docs/user/quick-deployment/)；HTTPS、PostgreSQL/Redis、多实例和运维配置见官网[生产部署指南](https://wp.llmxpm.com/docs/developer/deployment/)。

## 文档导航

| 文档 | 内容 |
| :--- | :--- |
| [用户文档](https://wp.llmxpm.com/docs/user/) | 快速上手、AI 协作、资产管理与交付 |
| [部署指南](https://wp.llmxpm.com/docs/developer/deployment/) | 部署选型、环境配置、备份、升级与排障 |
| [开发文档](https://wp.llmxpm.com/docs/developer/) | 本地开发、架构、接口与测试 |

## 仓库结构

```text
web-presentation/
├── backend/                 # Backend 控制面服务
├── editor/                  # Editor 创作工作台
├── runtime/                 # 演示文稿/页面运行时服务（Vue 3 + Vite）
├── renderer/                # 远程无头 Chromium 渲染服务
├── packages/                # 跨服务共享契约库
├── tests/                   # 根仓契约测试与 E2E smoke
├── docs/                    # 用户文档、开发文档和文档图片资源
├── scripts/                 # 本地开发、测试调度与契约校验脚本
└── deploy/                  # Compose 模板、Dockerfile 与备份恢复脚本
```

## License

当前仓库顶层内容采用 Apache License 2.0，见 [LICENSE](./LICENSE)。

`runtime/` 包含平台原生演示运行时服务，遵循其目录下声明的 GNU Affero General Public License v3.0 许可证，见 [runtime/LICENSE](./runtime/LICENSE)。

外部 Agent 接入代码由同级独立仓库承载：[web-presentation-cli](https://github.com/LLMxPM/web-presentation-cli)（官方 `wp` CLI、专用 API Client 与 Skill）与 [web-presentation-mcp](https://github.com/LLMxPM/web-presentation-mcp)（MCP 服务，待完成状态），主仓库仅保留平台 API、架构和集成文档。
