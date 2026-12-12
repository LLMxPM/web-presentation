# 管理员备份契约

管理端使用 Cookie 会话和 `require_platform_admin`，不向 External API 或智能体开放。统一前缀为 `/api/admin/backups`。字段定义见 [DTO](../../../backend/app/schemas/backup.py)，Editor 由 OpenAPI 生成类型。

| 方法与相对路径 | 输入 | 成功结果 |
| --- | --- | --- |
| GET 根路径 | 无 | `BackupOverview`，含策略、最近 50 条任务、恢复点、仓库容量、维护状态及计划执行时间。仓库未配置时返回 `available=false` 和提示 |
| POST `/check` | 无 | 在仓库锁内试写、刷盘、改名、回读并清理探针，返回含剩余空间的 `BackupOverview` |
| POST `/initialize` | 无 | 检查独立空目录并生成托管密钥，返回 `key_pending` 概览。待确认期间重复调用复用原设置 |
| POST `/recovery-key/download` | `BackupKeyRequest.password`，当前管理员密码 | 二次验证后返回 `application/octet-stream` 附件 `backup.key`，禁止缓存。仅限尚无恢复点的首次设置，外部密钥不可导出 |
| POST `/enable` | `BackupActivation`，含当前 `setup_id`、`key_saved=true` 和 `policy` | 202 和首次备份任务，成功后保存策略，`policy.enabled=false` 表示仅备份一次 |
| PUT `/policy` | `BackupPolicy`，全量替换，不接收目录和凭据 | 已保存策略 |
| POST `/snapshots` | 无 | 202 和 `BackupJob` |
| POST `/snapshots/{sid}/verify` | 恢复点 ID | 202 和校验任务 |
| DELETE `/snapshots/{sid}` | 恢复点 ID | 202 和清理任务 |
| POST `/jobs/{job_id}/cancel` | 当前任务 ID | 已请求取消的任务，轮询直到终态 |

未登录返回 401，普通用户返回 403，请求格式错误返回 422。任务冲突、未知恢复点和部署限制返回 409。仓库访问异常可返回 503。受理不保证成功，轮询同一任务 ID 的 `status`，终态为 `succeeded`、`failed` 或 `cancelled`。手动重试新建独立任务。任务执行和归档互斥，删除及最终回收不接受取消。用户触发的任务记录操作者 ID，自动任务记为 `scheduler`。

## 托管仓库首次设置

- 默认使用已挂载的 `/app/backups` 和业务数据目录的 `backup.key`。部署端可通过 `BACKUP_ROOT` 与 `BACKUP_KEY_FILE` 指定绝对路径。请求不接收文件路径。显式指定密钥时继续使用原仓库和策略接口。
- 概览只读。仅 `ready` 允许普通备份操作。托管空目录为 `not_initialized`，初始化后为 `key_pending`，即使 `available=false` 也要轮询首次任务和允许取消。`unsupported` 表示不支持的部署拓扑，`key_mismatch` 表示无法读取密钥或仓库身份验证失败，其他存储问题为 `storage_unavailable`。不得据此替换原密钥。
- 下载须携带受信 HTTPS 或本机回环 Origin，来源不符或管理员密码错误返回 403。只记录操作人。未确认密钥、设置批次已变更或任务正在运行时，启用返回 409。
- 加密的 `setup` 记录首次设置标识。首次任务用候选策略采集，复用发布前的全量回读并检查迁移版本。手动恢复点发布后，原子写入 `policy` 完成首次设置。失败或取消时未提交的策略不生效。既有仓库无需补写 `setup`。

## 维护和发布边界

- `app.state.backups` 管理单进程任务，独立线程处理数据库工具、对象读取和同步文件 IO。仓库用系统文件锁串行化变更及离线读取。多副本部署不启用该功能。
- 在线预复制后进入短时维护。拒绝新的 API 业务写请求并返回 503 `BACKUP_IN_PROGRESS`，保留进度查询、取消和内部 Worker 回执。等待已有写操作和活跃任务完成。每次新增后台业务队列或持久对象路径时，维护 [数据库快照适配器](../../../backend/app/db/backup.py) 的排空检查、引用枚举和排除项恢复逻辑。
- PostgreSQL 使用只读可重复读事务和 `pg_export_snapshot()`，SQLite 读取在线备份副本。只接受摘要和大小匹配的文件。S3 缺失时只读查找历史本地文件与字体旧桶，禁止在备份过程中触发迁移写入。
- `wp-backup-v1` 仓库以密钥认证身份。加密文件由 WPB1 文件头、12 字节随机 nonce、AES-GCM 密文和 16 字节标签组成。关联数据绑定用途。数据库和索引完整写入、校验后原子发布 `.meta`。清理先完整解析保留清单再删除失去引用的内容。
- 策略、调度日期、恢复点和最近任务写在仓库内。重启后不自动续跑中断操作。只在成功的定时任务后执行过期策略，时间按平台时区计算。手动恢复点由管理员维护。

恢复工具不依赖运行中的 API，实际替换和切流由部署端完成。参见[操作指南](../../deployment/operations/application-backup.md)。
