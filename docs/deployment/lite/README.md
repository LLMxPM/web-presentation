# 快速部署

本章节介绍 SQLite 单体版，适合体验、个人使用和小团队使用。Docker 命令行、飞牛 fnOS、群晖 DSM 均使用 `llmxpm/web-presentation:sqlite-lite`。单体版可在平台管理中[开启自动备份](../operations/application-backup.md)。如果需要 HTTPS、外部数据库、对象存储或多实例，请阅读[生产部署指南](../production/README.md)。

**形态说明（单容器即全部能力）**：`sqlite-lite` 是**单容器**部署，Backend、Runtime、Gateway 与页面截图 Chromium 浏览器四个长期进程均打包在同一个镜像内，由 `tini` 作为 PID 1 负责信号转发与子进程回收。你**不需要**准备任何 secret 密钥文件，**不需要**再启动第二个 Renderer 容器，也**不需要**配置复杂的必填环境变量——群晖 Container Manager、飞牛 fnOS 等图形界面路径也只需要创建一个容器即可完整运行。

## 核心特性：零必填变量、零密钥文件

- **0 必填环境变量**：直接启动容器即可运行；默认管理端口为 `8080:80`。
- **凭据与密钥自动生成**：
  - **AI 凭证加密密钥**：首次启动时自动生成 32 字节 Fernet 密钥并持久化保存在数据卷内（`/app/backend/data/ai_secret.key`），容器重启不丢失，无需手动生成与保管。
  - **管理员初始密码**：若未显式指定 `DEFAULT_ADMIN_PASSWORD`，系统首次启动会自动生成高强度随机密码并打印在容器启动日志中，登录后可点击右上角头像「修改密码」随时修改。
  - **内部通信凭证**：各子进程间共享密钥自动就地派生，杜绝占位符泄露。
- **内置截图引擎**：已发布镜像内置轻量 Chromium 与独立 Renderer 进程，页面缩略图、幻灯片快照开箱即用。

## 选择部署方式

| 方式 | 适合场景 | 指导 |
| :--- | :--- | :--- |
| Docker 命令行 | Linux、Windows、macOS 或云服务器 | [Docker 快速部署](./docker.md) |
| 飞牛 fnOS | 家庭服务器、软路由或国产 NAS | [飞牛 fnOS 快速部署](./fnos.md) |
| 群晖 DSM | 群晖 NAS | [群晖 Container Manager 快速部署](./synology.md) |
| 日常运维与升级 | 升级容器、备份还原数据、反代网络排障 | [SQLite 单体版日常维护指南](./maintenance.md) |

## 一键极简启动示例（零变量）

只需一行命令即可在本机启动完整服务：

```bash
docker run -d \
  --name web-presentation \
  --restart unless-stopped \
  -p 8080:80 \
  -v lite-data:/app/backend/data \
  -v lite-backups:/app/backups \
  llmxpm/web-presentation:sqlite-lite
```

启动后查看初始管理员密码：

```bash
docker logs web-presentation
```

在日志中即可看到形如 `[Lite 首启提示] 已为平台管理员账号 (admin) 自动生成初始随机密码` 的提示，使用该密码在浏览器访问 `http://127.0.0.1:8080` 登录。

## 可选外部访问配置

使用仓库中的编排模板 [`deploy/compose/compose.sqlite-lite.yml`](../../../deploy/compose/compose.sqlite-lite.yml)。若在局域网 NAS、私有云或自定义域名下访问，可按需补充以下外部入口环境变量：

| 配置 | 默认值 / 示例 | 作用 |
| :--- | :--- | :--- |
| `BACKEND_PUBLIC_BASE_URL` | `http://127.0.0.1:8080`（局域网示例：`http://192.168.1.20:8080`） | 浏览器访问平台的外部入口，系统用它生成平台链接 |
| `RUNTIME_PUBLIC_BASE_URL` | `http://preview.localhost:8080/runtime`（本机）；局域网可用 `http://preview.home.arpa:8080/runtime` | 默认要求独立预览主机名，通过局域网 DNS / hosts 解析到同一 Gateway；关闭隔离后可用业务 IP 加 `/runtime` |
| `PREVIEW_ORIGIN_ISOLATION_ENABLED` | `true` | 是否校验预览与私有构建的主机名隔离；受信私有部署可设为 `false`，使用下方单 IP 配置 |
| `CORS_ORIGINS` | `'["http://127.0.0.1:8080","http://localhost:8080"]'`（局域网示例：`'["http://192.168.1.20:8080"]'`） | 允许访问平台的浏览器来源，必须填写平台外部入口；业务写接口（含登录）要求浏览器来源精确命中该列表或 `BACKEND_PUBLIC_BASE_URL` |
| `DEFAULT_ADMIN_PASSWORD` | 留空（自动生成随机密码）或自定义强密码 | 首次建库时的管理员初始口令 |

### 局域网单 IP 访问（无域名）

仅在信任全部用户、页面源码及 AI 生成代码的私有部署中，可显式关闭预览源站隔离。假设 NAS 的固定 IP 为 `192.168.1.20`，将以下内容合并到 `platform-lite` 的 `environment` 中：

```yaml
BACKEND_PUBLIC_BASE_URL: "http://192.168.1.20:8080"
RUNTIME_PUBLIC_BASE_URL: "http://192.168.1.20:8080/runtime"
PREVIEW_ORIGIN_ISOLATION_ENABLED: "false"
CORS_ORIGINS: '["http://192.168.1.20:8080"]'
```

重建容器后，局域网设备直接访问 `http://192.168.1.20:8080`，无需配置 DNS 或 hosts。NAS 容器管理界面也可添加这四项环境变量。仅关闭开关不会自动替换已经配置的 `preview.localhost`，必须同时修改公开地址；`CORS_ORIGINS` 仍只填写实际工作台来源。

关闭后，预览与私有构建页面可以使用业务登录权限读写 API；票据与文件鉴权、版本绑定和消息来源检查仍然执行，但同源页面已不具备浏览器权限隔离。公开服务或多人不互信的部署应保留默认 `true`。恢复隔离时，重新配置独立的预览主机名、设为 `true` 并重建容器。

### 容器内地址与端口映射说明

SQLite 单体版将 Backend（8000）、Runtime（7373）、Renderer（7400）与 Gateway（80）运行在同一容器内，外部只需将容器的 `80` 端口映射为主机端口（如 `8080:80`）。所有容器内部通信（`RUNTIME_BASE_URL`、`RUNTIME_PREVIEW_JWKS_URL` 等）默认均绑定回环地址 `127.0.0.1`，**切勿将内部地址改为外部主机或局域网 IP**。

若修改宿主机映射端口（如改为 `18080:80`），且指定了外部访问地址，请将 `BACKEND_PUBLIC_BASE_URL`、`RUNTIME_PUBLIC_BASE_URL` 和 `CORS_ORIGINS` 中的端口同步修改为 `18080`。

## 部署后检查

```bash
curl -fsS http://127.0.0.1:8080/healthz
```

SQLite 数据库、本地资源、截图产物和持久化密钥保存在 `lite-data`（容器内 `/app/backend/data`）。`lite-backups` 独立保存[应用备份](../operations/application-backup.md)。迁移时保留两个卷和离线恢复密钥，不要执行 `docker compose down -v`。

## 适用规模与故障域

| 项 | 说明 |
| :--- | :--- |
| 推荐规模 | **5–10 人小团队**，预览并发**约 3**，常规演示文稿工作区（非海量资产库） |
| 承诺级别 | 容量验收前上述数字为产品目标规模，不是 SLA 或硬承诺；实际能力以主机配置和使用方式为准 |
| 故障域 | Backend、Runtime、Gateway 与 Renderer 合并在同一容器内。容器重启或内部任一进程异常退出会导致整容器重启，预览缓存、构建临时运行态与进行中的 AI Run 会丢失且不自动续跑；用户、项目、页面、资产等业务数据均保存在 `lite-data` 卷内不会丢失 |
| 进程与依赖边界 | Backend 虚拟环境不包含 Playwright，浏览器由容器内独立的 Renderer 进程持有 |
| 安全隔离边界 | 单容器内浏览器与 Backend 共享网络和文件系统命名空间，适合个人自用或互信小团队内部部署，**不等同于生产级多租户隔离** |

何时应升级至[生产部署](../production/README.md)：

- 面向多人不互信或需要渲染不可信页面代码；
- 需要 HTTPS、外部 PostgreSQL / Redis、对象存储、集中日志或多副本扩容；
- 需要将 Runtime 构建/检查、Renderer 浏览器与 Backend 控制面进行容器级与网络级隔离（使用 `compose.runtime-roles.yml`）。
