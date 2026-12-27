<!-- 文件功能：面向个人与小团队自托管用户介绍 SQLite 单体版的日常维护、无损升级、数据备份还原与网络排障。 -->
# SQLite 单体版日常维护指南

本指南专为使用 `llmxpm/web-presentation:sqlite-lite` 单容器镜像的个人及小团队自托管用户编写。单体镜像已将控制面 Backend、渲染引擎 Runtime、网关和截图用内置浏览器整合在一个容器中，日常维护非常轻量。**推荐规模：5–10 人小团队、预览并发约 3（目标规模，容量验收前不是 SLA）**；容器重启会丢失预览/构建临时运行态，业务数据不丢。

---

## 1. 容器无损升级

平台发布新版本后，推荐按照以下流程升级。

### 1.1 为什么升级不会丢失数据？
只要你在启动容器时挂载了命名数据卷（如 `lite-data`）或宿主机目录（如 `/app/backend/data`），所有业务数据（项目、页面、组件、主题、图片资源以及 SQLite 数据库文件）均持久化保存在宿主机上，不会因容器重建而丢失。

在[管理页恢复](../operations/application-backup.md)后，Lite 入口读取卷根的 `.wp-active.json`。其中 `active` 为空表示沿用卷根，否则活动数据库和业务密钥在 `.wp-versions/<active>/` 下。独立恢复的对象与数据库版本配对，轻量回滚可继续引用较早的对象版本。使用 `OBJECT_STORAGE_LOCAL_ROOT` 时对象版本位于独立的对象卷，需要同时保留两个卷及隐藏目录。`backup.key` 仍保留在卷根。切换后原目录仍在，卷根数据库可能已经是历史副本。整卷迁移必须包含隐藏目录和指针，不要直接修改指针、覆盖单个数据库、使用忽略活动指针的旧版入口，或把切换前的副本当作当前数据。需要回到其他时间点时，优先在管理页选择相应恢复点，重新预检并切换。

出现「活动版本指针缺失」时先停机，完整复制私有卷、对象卷与隐藏文件。将 `.wp-active.copy.json` 与最近一次成功切换结果、各版本数据库和 `restore-settings.json` 对照。副本可能落后于主记录，不能按最新目录时间猜测。确认副本指向最后已提交的版本、没有 `pending`、数据库和密钥齐全后，可在停机状态从该副本恢复缺失的 `.wp-active.json`，保持原属主和权限。无法确认时，先在隔离目录恢复独立备份。不要删除 `.wp-ever-active` 或让旧入口初始化空库。

容器或服务**重启后**，预览缓存、构建中的临时运行态等会失效（属设计内行为，业务数据不丢）；重新打开预览或重新触发构建即可恢复。SQLite 单体版使用进程内运行态，不需要、也不支持额外 Redis。

### 1.2 Docker Compose 升级流程

在你的 `compose.yaml` 所在目录下执行：

```bash
# 1. 拉取最新镜像
docker compose pull

# 2. 重建并重启服务（Docker 会自动保留原有数据卷挂载）
docker compose up -d

# 3. 检查运行状态与健康检查
docker compose ps
docker compose logs -f platform-lite
```

### 1.3 飞牛 fnOS / 群晖 Container Manager 升级流程
1. 进入容器管理套件中的“镜像”/“映像”列表，重新拉取 `llmxpm/web-presentation:sqlite-lite` 最新镜像。
2. 停止当前运行的 `web-presentation-lite` 容器。
3. 点击“更新”或“重置”容器（确保挂载目录保持原样），再启动容器。
4. 启动后通过浏览器访问验证。

---

## 2. 数据备份与恢复

新版模板可直接进入「设置与管理 → 平台管理 → 备份与恢复」，另存密钥后开启每日备份。旧容器补挂目录及迁移要求见[应用备份指南](../operations/application-backup.md)。切换到 S3 后，单独复制本地数据卷会遗漏远端文件。

生产或自建环境中最重要的事情是定期备份数据。

### 2.1 备份的核心对象
完整的备份只需备份**挂载的数据目录 / 数据卷**：
- **SQLite 数据库**：`web_presentation.db`（SQLite 主库及 WAL 临时文件）；
- **用户资产**：上传的图片、视频、字体等静态资源；
- **渲染产物**：页面缩略图、快照与构建产物；
- **凭据与秘钥**：大模型 API Key 加密秘钥（自动落盘于 `ai_secret.key`）以及 Runtime RSA 秘钥对；只要完整备份数据目录，所有秘钥便完整保留，无需单独手工转抄环境变量中的 Fernet 秘钥。

### 2.2 冷备份操作（推荐，最安全）

SQLite 在处于写入时直接复制数据库文件可能导致 WAL 日志未合并。推荐短暂停止容器后打包：

```bash
# 1. 短暂停止容器
docker compose stop platform-lite

# 2. 打包宿主机挂载目录（假设数据保存在 /data/web-presentation）
tar -czvf web-presentation-backup-$(date +%Y%m%d).tar.gz /data/web-presentation/data compose.yaml

# 3. 启动容器恢复服务
docker compose start platform-lite
```

如果使用的是 Docker 命名数据卷 `lite-data`，可通过辅助容器一键导出：

```bash
docker run --rm \
  -v lite-data:/data \
  -v $(pwd):/backup \
  alpine tar -czvf /backup/lite-data-backup-$(date +%Y%m%d).tar.gz -C /data .
```

### 2.3 数据恢复流程

在全新机器或系统重装后恢复服务：

1. 准备好你的 `compose.yaml`，并确保 `AI_SECRET_ENCRYPTION_KEY` 与原环境完全一致；
2. 将备份的压缩包解压回对应的数据目录（或导入到新的 Docker volume 中）；
3. 确保数据目录的读写权限正常；
4. 启动容器：`docker compose up -d`；
5. 登录验证数据完整性与 AI 设置。

---

## 3. 局域网访问、反向代理与域名配置

许多个人或小团队部署在家用 NAS、内网服务器或轻量云主机上，常常遇到“内网能打开但页面无法预览”、“换了域名后报错”等网络配置问题。

### 3.1 三个关键环境变量的关系

在修改访问端口、绑定个人域名或配置 HTTPS 时，请确保以下三个变量保持联动：

| 环境变量 | 规则与示例 | 注意事项 |
| :--- | :--- | :--- |
| `BACKEND_PUBLIC_BASE_URL` | 浏览器访问平台的完整公网/局域网根地址<br>如：`http://192.168.1.50:8080` 或 `https://ppt.yourdomain.com` | **结尾不要带斜杠**；用于平台生成公开链接和回调 |
| `RUNTIME_PUBLIC_BASE_URL` | 独立预览主机名<br>如：`http://preview.home.arpa:8080/runtime` 或 `https://preview.yourdomain.com/runtime` | DNS / hosts 指向同一 Gateway；业务 Cookie 保持 host-only，预览域不加入业务 CORS |
| `CORS_ORIGINS` | 合法的浏览器 Origin JSON 数组<br>如：`'["http://192.168.1.50:8080"]'` 或 `'["https://ppt.yourdomain.com"]'` | **必须为合法 JSON 数组字符串**；若来源不在列表中，前端 API 请求将被浏览器拦截。业务写接口（含登录）要求浏览器来源精确命中该列表或 `BACKEND_PUBLIC_BASE_URL`，否则返回 403 `UNTRUSTED_BUSINESS_ORIGIN` |

> **提示**：`RUNTIME_BASE_URL`、`RUNTIME_PREVIEW_JWKS_URL` 和 `RUNTIME_BACKEND_API_BASE_URL` 是容器内部回源地址，保持镜像内置的 `127.0.0.1` 即可，**绝对不要**改成公网域名或局域网 IP。

上述表格描述默认隔离模式。受信私有部署没有域名或局域网 DNS 时，可显式设 `PREVIEW_ORIGIN_ISOLATION_ENABLED=false`，将 `RUNTIME_PUBLIC_BASE_URL` 改为业务地址加 `/runtime` 后重建容器；预览和私有构建代码将共享业务权限。完整示例见[局域网单 IP 访问](README.md#局域网单-ip-访问无域名)。

### 3.2 使用 Nginx / NPM 反向代理与 HTTPS

如果你在平台前端挂载了 Nginx Proxy Manager (NPM)、Caddy 或群晖反向代理并开启了 HTTPS：

1. 将 `BACKEND_PUBLIC_BASE_URL` 改为 `https://ppt.yourdomain.com`；
2. 为独立预览域配置 DNS / TLS，将 `RUNTIME_PUBLIC_BASE_URL` 改为 `https://preview.yourdomain.com/runtime`，转发到同一 Gateway；
3. 将 `CORS_ORIGINS` 改为 `'["https://ppt.yourdomain.com"]'`；
4. 反向代理配置时，请确保传递标准代理头（`Host`、`X-Real-IP`、`X-Forwarded-For`、`X-Forwarded-Proto`），并支持 WebSocket 和 Server-Sent Events (SSE) 长连接（不要开启 Response Buffering 缓冲）。
