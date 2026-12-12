# 应用备份与离线恢复

适用于单 Backend 进程的 SQLite Lite 和 PostgreSQL 部署。数据源可为本地文件、S3 兼容存储或仍留有本地历史文件的 S3 部署。备份目标是本机独立目录或已挂载的 NAS。建议放在独立设备上。NAS 需要支持排他文件锁、同目录原子改名和持久写入。

## 首次启用

1. 在宿主机准备一个仅供本实例使用的空目录。例如 `/mnt/nas/wp-backups`。确认 NAS 已真实挂载，服务账号有读写权限。不要与业务目录嵌套、多个实例共用或放在网站静态目录中。
2. 在已有 Backend 容器内生成一次恢复密钥。以下命令在仓库根执行，Lite 已经使用默认数据卷。生产版替换 Compose 文件和服务名为实际 Backend。

   ```sh
   docker compose -f deploy/compose/compose.sqlite-lite.yml exec platform-lite \
     python -m app.scripts.backup keygen --key-file /app/backend/data/backup.key
   ```

   已存在的文件不会被覆盖。**现在就把密钥单独保存在安全的离线位置**。也可以在安全环境生成后通过只读 secret 文件挂载。丢失密钥无法解密。密钥与备份一起泄漏会暴露所有用户数据和模型凭证。
3. 在原服务的 `environment` 里添加以下两项，在原 `volumes` 列表里追加独立目录。保留原数据卷。只在 Backend 或 Lite 容器配置。已有生产 `env_file` 也可用相同变量名。

   ```yaml
   environment:
     BACKUP_ROOT: /app/backups
     BACKUP_KEY_FILE: /app/backend/data/backup.key
   volumes:
     - lite-data:/app/backend/data
     - /mnt/nas/wp-backups:/app/backups
   ```

4. 在维护时段用更新的配置重新创建服务。登录平台管理员，进入「设置与管理 → 平台管理 → 备份与恢复」。先执行一次手动备份，确认恢复预检成功，再安排定时任务。

默认不自动备份。需要使用本机 Python 命令时，在仓库根将示例中的 `python` 换成 `uv run --project backend python`。非容器的 PostgreSQL 部署需将与服务端主版本匹配的 `pg_dump` 和 `pg_restore` 加入 PATH。平台镜像内置 PG16 和 PG18 工具，已验证 PG16。请保持源库与恢复库主版本一致。

## 备份范围与保留

- 每次包含一份完整业务数据库和文件索引，文件内容按 SHA256 去重。包括归档资源、历史资源、字体、AI 会话上传和工具图片。截图和构建 ZIP 默认包含。排除后恢复会清空对应指针，旧构建归档无法再下载。临时渲染文件、缓存、Redis 锁和日志不随备份恢复。
- 仓库使用 AES-256-GCM 加密。必须整体保留 `identity`、`snapshots/`、`objects/` 和管理文件。不要只复制最新清单或手动删除对象。跨设备复制仓库时先关闭计划，等任务结束。
- 先在线预复制，再拦截业务写请求，最多等待 90 秒排空在途任务。达到等待上限会失败并恢复写入。快照和剩余文件复制仍会占用维护窗口，持续时间取决于数据库大小和存储速度。写请求收到 HTTP 503 后应稍后重试。数据库快照明文暂存在 Backend 的私有临时目录，须预留空间并保护临时盘。解除维护后加密数据库并完整回读校验，只有通过才发布。
- 每天按 `APP_TIMEZONE` 运行，默认 03:00。服务停机后当天可补跑一次，失败需手动重试。自动备份成功后按自然日、周、月分别保留最新一份，默认最近 7 个有备份的日、4 个周、6 个月，取并集。手动点长期保留。清理只删除失去全部引用的内容。界面展示最近 50 条任务，另请保存 Backend 审计日志。
- 备份包含 AI 加密密钥、当前 RSA 签名私钥、当前服务凭证以及数据库中的系统设置。部署文件、环境变量、外部数据库和存储接入配置、轮换期的旧签名材料、镜像 digest 仍需按[备份与恢复](./backup-restore.md)独立留存。备份密钥不写入快照。
- 暂不支持并行写入的多实例和多进程部署。声明 `BACKEND_MULTI_INSTANCE=true` 或明确配置多个 Worker 时会禁用。备份期间不要用外部程序改写数据库、密钥或存储桶。

## 在隔离环境恢复

使用与原数据库迁移版本匹配的镜像和原恢复密钥。无需运行原 Backend。在独立容器挂载仓库、密钥、可持久化的目标父目录，命令在 `/app/backend` 执行。仓库需要可创建锁文件。目标目录必须尚不存在。离线命令从进程环境或参数读取路径。

```sh
export BACKUP_ROOT=/app/backups
export BACKUP_KEY_FILE=/run/secrets/backup.key
python -m app.scripts.backup list
# 设置 SNAPSHOT 为列表中的完整 id
python -m app.scripts.backup verify --snapshot "$SNAPSHOT"
python -m app.scripts.backup restore --snapshot "$SNAPSHOT" --destination /restore/new-data
```

PostgreSQL 还需在恢复前通过安全环境注入 `WP_RESTORE_DATABASE_URL`，指向隔离服务器上尚未创建的新库。恢复账号需要连接维护库 `postgres` 和建库权限。工具始终执行新建，拒绝复用、清空或覆盖已有库。额外预留数据库服务器空间。失败时已新建的库可能留在隔离服务器上，请检查原因后选用另一个新库重试。

恢复会验证密文、摘要、版本及模型凭证，清空旧登录会话和数据库中的存储连接设置。**包括 S3 在内的文件统一恢复到新目录的本地存储**。启动前确保 `ASSET_STORAGE_DRIVER=local`，清除指向生产桶的环境覆盖。不要把演练实例接入生产 Redis、Worker、外部任务或存储。新目录包含明文数据和密钥，必须限制访问。

- Lite 将新目录挂载为 `/app/backend/data`。新库文件名为 `web_presentation.db`。应用会读取 `ai_secret.key` 和 `runtime_rsa_key.pem`，不要用空白环境或其他实例的密钥覆盖。
- PostgreSQL 将 `DATABASE_URL` 切到刚恢复的新库，挂载新数据目录，按原部署注入 AI 和 RSA 密钥。检查 `restore-settings.json` 中的签名标识、时区、服务凭证，按实际拓扑配置 Backend、Runtime、Renderer。该文件仅用于人工核对，不能对外公布。也可重新生成匹配的 Worker 凭证。
- 管理页的「恢复预检」验证仓库内容和当前迁移版本，不会试写目标。正式切换前执行[恢复后验证清单](./backup-restore.md#6-恢复后验证清单不能只验-db)，验证既有账号、页面、资源、历史 ZIP 和预览，重新生成截图和构建。隔离验证通过后才切流，保留原库和原目录作为退路。新实例配置自动计划前确认未与原实例共用仓库。
