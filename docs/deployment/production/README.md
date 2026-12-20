<!-- 文件功能：面向部署人员说明 web-presentation 生产环境 Docker Compose 部署、公网 URL、验证、升级回滚与排障入口。 -->
# 生产部署指南

本文档说明如何使用 `deploy/` 目录在生产环境部署 `web-presentation`。所有正式部署模板默认只拉取 CI/CD 已发布镜像。

**部署形态收敛口径（两种方式 / 三个模板）：**

- **Lite 轻量版（单容器）**：`deploy/compose/compose.sqlite-lite.yml`，内置 Backend、Runtime、Renderer（含 Chromium）与 Gateway 四个进程，零必填变量、零密钥文件，见 [Lite 快速部署](../lite/README.md)。
- **生产版（多容器拓扑）**：提供 `compose.prod.yml`（小团队单 Runtime 全角色）与 `compose.runtime-roles.yml`（**官方生产主路径**，分角色 + 资源隔离），使用 PostgreSQL、Redis 与独立 `web-presentation-renderer` 容器。配置治理原则见[配置与环境变量治理](../../developer/architecture/config-governance.md)。

## 文档导航

| 文档 | 内容 |
| :--- | :--- |
| [Compose 部署说明](./compose.md) | 三个 compose 模板差异、副本扩容与滚动发布 |
| [部署环境变量](./env-vars.md) | 生产环境变量完整分组与关键约束 |
| [多 Backend 与密钥一致性](./multi-backend.md) | 多 Backend 共享存储/密钥前提、密钥轮换与 AI Run 停机语义 |
| [版本兼容矩阵与升级窗口](./compatibility-matrix.md) | 历史固定组合、同版升级、摘流策略与 Run 收敛边界 |
| [执行隔离与权限矩阵](./execution-isolation.md) | 构建领取器、编译子进程边界与权限矩阵 |
| [CI/CD 与容器发布](./cicd.md) | 平台、Runtime、Renderer 镜像构建与发布策略 |
| [运维操作总览](../operations/README.md) | 应用备份、手动灾备、升级回滚与部署排障 |

## 镜像与模板文件

常规生产部署涉及三个业务镜像（另有单容器版 `llmxpm/web-presentation:sqlite-lite`）：

- `llmxpm/web-presentation:latest`：平台镜像，包含 Backend、Editor 静态资源和 Gateway Nginx。
- `llmxpm/web-runtime-vue:latest`：Runtime 镜像，负责预览、诊断入口和构建。
- `llmxpm/web-presentation-renderer:latest`：Renderer 镜像，负责独立无头 Chromium 截图与页面诊断。

| 文件 | 作用 |
| :--- | :--- |
| `deploy/compose/compose.sqlite-lite.yml` | SQLite + `memory://` 轻量版；单镜像单容器内置全部服务（含 Chromium），零必填变量 |
| `deploy/compose/compose.prod.yml` | runtime-all 兼容生产版，拆分 `backend-migrate`、`backend`、`runtime`、`renderer`、`gateway`，读取 `deploy/.env` |
| `deploy/compose/compose.runtime-roles.yml` | **官方生产主路径**：分角色单机版，`runtime-preview` / `runtime-build` / `runtime-check` 各一实例，Backend 读取 `deploy/.env`，Runtime 只读取 `deploy/runtime.env`，Gateway 只代理预览 |
| `deploy/.env.example` | 供生产模板 Backend 复制为 `deploy/.env` 使用 |
| `deploy/runtime.env.example` | 供分角色模板 Runtime 复制为 `deploy/runtime.env` 使用，不包含平台密钥 |
| `deploy/docker/nginx/web-presentation.conf` | 平台镜像内置 Gateway 配置，托管 Editor 并代理 Backend 与 Runtime |

> 模板差异、多实例扩容和网络隔离细节见 [Compose 部署说明](./compose.md)。

## 前置条件

- 已安装 Docker Engine 与 Docker Compose v2。
- 生产模板需要已准备可访问的 PostgreSQL 与 Redis，以及对应业务镜像拉取权限。
- 需要 HTTPS 时，建议在外层 Nginx、Traefik 或云负载均衡终止 TLS，再转发到 compose 暴露的 HTTP 端口。
- 需要精确回滚时，多容器拓扑应把平台、Runtime、Renderer 镜像固定到同一发布版本的标签或 digest；轻量版只需固定 `sqlite-lite-<release_tag>`。

## 最小配置

复制环境变量模板：

```bash
cp deploy/.env.example deploy/.env
# 分角色模板还需：
cp deploy/runtime.env.example deploy/runtime.env
```

Windows PowerShell：

```powershell
Copy-Item .\deploy\.env.example .\deploy\.env
Copy-Item .\deploy\runtime.env.example .\deploy\runtime.env
```

`deploy/.env` 至少修改以下变量（完整变量分组与约束见[部署环境变量](./env-vars.md)）：

| 变量 | 要求 |
| :--- | :--- |
| `BACKEND_PUBLIC_BASE_URL` | Backend 对外公开地址，用于生成资源、截图、构建产物和预览入口链接 |
| `RUNTIME_PUBLIC_BASE_URL` | 默认使用独立预览主机名，例如 `https://preview.example.com/runtime` |
| `PREVIEW_ORIGIN_ISOLATION_ENABLED` | 默认 `true`；受信私有部署可显式关闭以使用同主机名预览和私有构建，用户代码将共享业务权限 |
| `RUNTIME_SERVER_BASE_PATH` | Runtime Vite 资源挂载路径，应与 `RUNTIME_PUBLIC_BASE_URL` 的 URL path 一致（如 `/runtime/` 或 `/`） |
| `CORS_ORIGINS` | JSON 数组字符串，包含浏览器访问平台的公网来源 |
| `DATABASE_URL` | 已有 PostgreSQL 连接串，数据库和用户需提前创建 |
| `REDIS_URL` | 已有 Redis 连接串 |
| `DEFAULT_ADMIN_PASSWORD` | 首次启动创建默认管理员时使用 |
| `AI_SECRET_ENCRYPTION_KEY` | 长期 Fernet 密钥，用于加密用户模型凭证；必须重新生成并长期保存 |

生成 `AI_SECRET_ENCRYPTION_KEY`（32 字节随机值的 URL-safe base64 编码）：

```powershell
python -c "import base64, os; print(base64.urlsafe_b64encode(os.urandom(32)).decode())"
```

> 更换 `AI_SECRET_ENCRYPTION_KEY` 会导致已有模型凭证无法解密，轮换前必须按[密钥平滑迁移与轮换指南](../../developer/backend/ai-secret-rotation.md)执行密文迁移。

正式 HTTPS 部署请确保 `SESSION_SECURE=true`（`deploy/.env.example` 已默认启用）。AI 会话、run、事件、消息、工具调用和 HITL 状态写入 Backend 主库 `ai_agent_*` 表，随常规数据库备份和 Alembic 迁移一起管理。

## 公网 URL 配置

默认 `PREVIEW_ORIGIN_ISOLATION_ENABLED=true`，平台与预览使用不同主机名，两者均可转发到同一 `gateway:80`。预览域的 `/runtime/` 和 `/build-artifacts/` 必须可达；旧 `/public` 与 `/media` 保持关闭。业务登录 Cookie 不设置父域 Domain，预览域不加入业务 CORS。

```text
BACKEND_PUBLIC_BASE_URL=https://presentation.example.com
RUNTIME_PUBLIC_BASE_URL=https://preview.example.com/runtime
RUNTIME_SERVER_BASE_PATH=/runtime/
CORS_ORIGINS=["https://presentation.example.com"]
```

为两个主机名配置 DNS 与 TLS 后转发到同一 Gateway。同一业务主机名仅换端口不能隔离 Cookie，远程同主机名配置将返回 `PREVIEW_ORIGIN_NOT_ISOLATED`。受信私有部署无可用域名时，可按[局域网单 IP 访问](../lite/README.md#局域网单-ip-访问无域名)显式关闭隔离。

如需拆分独立域名给 Backend / Runtime：

```text
BACKEND_PUBLIC_BASE_URL=https://api.presentation.example.com
RUNTIME_PUBLIC_BASE_URL=https://runtime.presentation.example.com
RUNTIME_SERVER_BASE_PATH=/
CORS_ORIGINS=["https://presentation.example.com"]
```

此时外层反代需分别将：

- `presentation.example.com` 转发到 `gateway:80`（Editor 静态资源）；
- `api.presentation.example.com` 转发到 `backend:8000`（`/api` 和可信 `/preview` 宿主页，不开放 `/public` 与 `/media`）；
- `runtime.presentation.example.com` 转发到 `runtime:7373`（不加 `/runtime` 前缀，保留 `/build-artifacts/` 到 Backend 的受保护代理）。

`RUNTIME_BASE_URL=http://runtime:7373` 是 Backend 访问 Runtime 的内网地址，不是浏览器地址；`RUNTIME_SERVER_BASE_PATH` 对应 `RUNTIME_PUBLIC_BASE_URL` 的路径部分（规范化为以 `/` 开头和结尾）。

## 启动部署

进入 `deploy/` 目录执行：

```bash
# 分角色单机版（官方生产主路径）
cd deploy
docker compose -f compose/compose.runtime-roles.yml config
docker compose -f compose/compose.runtime-roles.yml pull
docker compose -f compose/compose.runtime-roles.yml up -d

# runtime-all 兼容生产版（小团队）
docker compose -f compose/compose.prod.yml config
docker compose -f compose/compose.prod.yml pull
docker compose -f compose/compose.prod.yml up -d
```

生产模板由 `backend-migrate` 容器在 `backend` 启动前执行 `alembic upgrade head`。Redis 只保存短生命周期预览 artifact、构建状态和锁；主数据仍由 PostgreSQL 管理。

## 验证与日志

```bash
cd deploy
docker compose -f compose/compose.runtime-roles.yml ps
curl -fsS http://127.0.0.1:80/healthz
docker compose -f compose/compose.runtime-roles.yml logs -f
```

Windows PowerShell 若 `curl` 被映射为 `Invoke-WebRequest`，可改用 `curl.exe`。

应用侧业务日志默认以 JSON Lines 输出到 stdout，便于接入 Loki / ELK。部署模板默认关闭 Gateway、Backend 和 Runtime 的访问日志以降低 IO 成本；错误日志、业务日志和浏览器错误上报仍保留。`gateway` 会生成或透传 `X-Request-ID`，`backend` 在响应头返回同一个请求 ID。常用日志开关：

```text
LOG_LEVEL=INFO
LOG_FORMAT=json
ACCESS_LOG_ENABLED=false
CLIENT_ERROR_LOG_ENABLED=true
CLIENT_ERROR_LOG_MAX_BYTES=16384
RUNTIME_LOG_LEVEL=info
RUNTIME_LOG_FORMAT=json
RUNTIME_ACCESS_LOG_ENABLED=false
```

临时排查访问链路时可开启 `ACCESS_LOG_ENABLED=true` 或 `RUNTIME_ACCESS_LOG_ENABLED=true` 并重建对应容器。

## 访问链路

```mermaid
flowchart LR
    Browser["浏览器"] --> Gateway["gateway / Nginx"]
    Gateway --> Editor["Editor 静态资源"]
    Gateway --> Backend["Backend / backend:8000"]
    Gateway --> Runtime["runtime:7373"]
    Backend --> Database["PostgreSQL"]
    Backend --> RuntimeState["Redis"]
    Backend --> Runtime
    Backend --> Renderer["renderer:7400"]
    Renderer --> Runtime
    Runtime --> Backend
```

关键路径：

- `/` 由 Gateway 返回 Editor 静态资源。
- `/api`、受保护 `/build-artifacts`、可信 `/preview` 宿主页及精确路径 `/openapi.json` 代理到 Backend。
- `/media`、`/public` 及其子路径返回 404；Backend 不再挂载对象存储根目录。
- `/runtime/` 代理到 Runtime 并保留前缀。
- Backend 通过 `RUNTIME_BASE_URL` 访问 Runtime，通过受信控制 API 调度 Renderer；Runtime 通过 `RUNTIME_BACKEND_API_BASE_URL` 回源 Backend。

## 数据、对象存储与备份

生产模板通过 `backend-data` volume 保存本地资源、截图和构建产物（`ASSET_STORAGE_DRIVER=local`）。不要在生产环境执行 `docker compose down -v`。对象存储模式设 `ASSET_STORAGE_DRIVER=s3` 并补齐 `S3_ENDPOINT_URL`、`S3_ACCESS_KEY`、`S3_SECRET_KEY`、`S3_BUCKET`。

备份与恢复详见 [运维操作总览](../operations/README.md)（单进程可视化备份见[应用备份与恢复](../operations/application-backup.md)，多副本/全清单灾备见[备份与恢复](../operations/backup-restore.md)）。

### OCI Object Storage 路径式寻址

使用 OCI S3 兼容端点时，给每个 Backend 配置路径式寻址。`S3_ENDPOINT_URL` 填含 Object Storage namespace 的端点，桶名另填 `S3_BUCKET`。以下以大阪区域为例，桶访问类型为 `NoPublicAccess`（参考 [OCI S3 兼容接口](https://docs.oracle.com/en-us/iaas/Content/Object/Tasks/s3compatibleapi.htm)）：

```dotenv
ASSET_STORAGE_DRIVER=s3
S3_ENDPOINT_URL=https://<namespace>.compat.objectstorage.ap-osaka-1.oci.customer-oci.com
S3_REGION=ap-osaka-1
S3_BUCKET=<private-bucket>
```

在 `deploy/.env` 配置上述变量并通过凭据注入提供 `S3_ACCESS_KEY`、`S3_SECRET_KEY`（使用仅有目标私有桶权限的身份）。新建 `deploy/compose/oci-s3.aws-config`：

```ini
[default]
s3 =
    addressing_style = path
    signature_version = s3v4
```

新建 `deploy/compose/compose.oci-s3.yml` 只读挂载到每个 `backend` 副本：

```yaml
services:
  backend:
    environment:
      AWS_CONFIG_FILE: /run/wp-s3-aws-config
    volumes:
      - ./oci-s3.aws-config:/run/wp-s3-aws-config:ro
```

从 `deploy/` 目录叠加启动（兼容模板将第一个文件改为 `compose/compose.prod.yml`）：

```bash
docker compose -f compose/compose.runtime-roles.yml -f compose/compose.oci-s3.yml up -d
```

若 OCI 返回 `SignatureDoesNotMatch`，先确认 Backend 容器可读 `AWS_CONFIG_FILE`，再核对 `addressing_style = path`、端点、区域与密钥。

## 升级、回滚与排障

升级与回滚流程：

1. 固定新旧镜像 digest，暂停新业务写入并排空页面、构建与截图任务；停止旧 Backend，预览多副本采用**整池切换**（详见[版本兼容矩阵](./compatibility-matrix.md#31-预览角色同版池切换与排空)）。
2. 备份数据库、资源/产物、密钥与配置，记录 `alembic_version`。
3. 使用固定版本执行 `docker compose pull` 与 `docker compose up -d`（由 `backend-migrate` 执行一次候选迁移）。
4. 核对迁移 revision、Runtime 发布身份和各容器镜像，验证登录、资源、预览、PNG 与 ZIP 后恢复入口。

详细操作见[升级与回滚](../operations/upgrade-rollback.md)与[部署排障](../operations/troubleshooting.md)。

## CLI OpenAPI 契约入口

CLI endpoint 使用平台 Gateway 根地址（不含 `/api/v1`）。外层代理必须保留 `/openapi.json`，内置 Gateway 将该精确路径代理到 Backend；该入口无需 PAT，不开放额外文档 UI。

发布后执行只读检查（使用实际外部 Gateway 地址）：

```powershell
uv run --project backend python scripts/contracts/check-gateway-openapi.py https://presentation.example.com
```

真实 Nginx 隔离回归入口为 `uv run --project backend python scripts/contracts/test-gateway-openapi.py`（需要 Docker）。先发布平台镜像并更新 Gateway，外部契约检查通过后再升级 CLI/Skill。
