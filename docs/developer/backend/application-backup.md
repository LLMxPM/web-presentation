# 管理员备份契约

管理端使用 Cookie 会话和 `require_platform_admin`，不向 External API 或智能体开放。统一前缀为 `/api/admin/backups`。字段定义见 [DTO](../../../backend/app/schemas/backup.py)，Editor 由 OpenAPI 生成类型。

| 方法与相对路径 | 输入 | 成功结果 |
| --- | --- | --- |
| GET 根路径 | 无 | `BackupOverview`，含策略、最近 50 条任务、恢复点、仓库容量、维护状态及计划执行时间。仓库未配置时返回 `available=false` 和提示 |
| POST `/check` | 无 | 在仓库锁内试写、刷盘、改名、回读并清理探针。PostgreSQL 另用正式导出路径执行 `pg_dump --version`，核对服务端主版本。返回含剩余空间的 `BackupOverview`，`notice` 提供客户端检测结果。客户端不可用、版本过低或无法读取服务版本时返回 409 `BACKUP_CONFLICT`。不创建备份或改写任务历史 |
| POST `/initialize` | 无 | 检查独立空目录并生成托管密钥，返回 `key_pending` 概览。待确认期间重复调用复用原设置 |
| POST `/recovery-key/download` | `BackupKeyRequest.password`，当前管理员密码 | 二次验证后返回 `application/octet-stream` 附件 `backup.key`，禁止缓存。仅限尚无恢复点的首次设置，外部密钥不可导出 |
| POST `/enable` | `BackupActivation`，含当前 `setup_id`、`key_saved=true` 和 `policy` | 202 和首次备份任务，成功后保存策略，`policy.enabled=false` 表示仅备份一次 |
| PUT `/policy` | `BackupPolicy`，全量替换，不接收目录和凭据 | 已保存策略 |
| POST `/snapshots` | 查询参数 `mode=independent` 或 `lightweight`，省略时沿用策略 | 202 和 `BackupJob`，不更新计划 |
| POST `/jobs/{job_id}/abandon` | `password` 和失败任务 `missing` 中的一条 `record` | 复核受信来源、管理员密码、空间所有者、历史记录和实际缺失。确认后返回 `ok`，过期或已恢复返回 409 |
| POST `/rebind` | `password`、`driver`，S3 另需桶和凭据，可传端点和区域 | 轻量恢复授权仅可消费一次。受信来源和管理员密码必需，无授权返回 409，不覆盖环境变量 |
| POST `/snapshots/{sid}/verify` | 恢复点 ID | 202 和校验任务 |
| POST `/snapshots/{sid}/exports` | 恢复点 ID | 202 和 `export` 任务。完成后返回 `archive_bytes`、`download_until` |
| GET `/exports/{job_id}/download` | 导出任务 ID，可带 Range | 200 或 206 加密 ZIP，复核平台管理员、登录会话和源恢复点 |
| POST `/restores` | `snapshot_id` 或 `size` 二选一 | 201 和 `RestoreStatus`。每实例同时一个会话，空闲一小时过期 |
| PUT `/restores/{rid}/parts/{number}` | 从零开始连续提交二进制分片，可带 `X-Part-SHA256` | 返回累计接收字节数。每片 8 MiB，尾片按剩余大小。相同内容重试幂等 |
| POST `/restores/{rid}/preflight` | 仓库来源传 `{}`，外部包传 `key` 文本 | 202 异步校验，成功后状态为 `checked`，返回摘要、容量和 `confirmation` |
| POST `/restores/{rid}/execute` | `confirmation`、当前管理员 `password`，可选 `use_historical`（默认关闭） | 202 恢复至全新目录，完成后为 `ready` |
| POST `/restores/{rid}/activate` | `confirmation`、当前管理员 `password`，要求 `can_activate=true` | 202 进入不可取消的排空与切换阶段 |
| GET `/restores/{rid}` | 恢复会话 ID | 当前登录会话可查询阶段、进度和脱敏失败原因 |
| POST `/restores/{rid}/cancel` | 恢复会话 ID | 202 请求中止任务或丢弃副本 |
| DELETE `/snapshots/{sid}` | 恢复点 ID | 202 和清理任务 |
| POST `/jobs/{job_id}/cancel` | 当前任务 ID | 已请求取消的任务，轮询直到终态 |

未登录返回 401，普通用户返回 403，请求格式错误返回 422。任务冲突、未知恢复点和部署限制返回 409。仓库访问异常可返回 503。受理不保证成功，轮询同一任务 ID 的 `status`，终态为 `succeeded`、`failed` 或 `cancelled`。手动重试新建独立任务。任务执行和归档互斥，删除及最终回收不接受取消。用户触发的任务记录操作者 ID，自动任务记为 `scheduler`。

## 托管仓库首次设置

- 默认使用已挂载的 `/app/backups` 和业务数据目录的 `backup.key`。部署端可通过 `BACKUP_ROOT` 与 `BACKUP_KEY_FILE` 指定绝对路径。请求不接收文件路径。显式指定密钥时继续使用原仓库和策略接口。
- 概览只读。仅 `ready` 允许普通备份操作。托管空目录为 `not_initialized`，初始化后为 `key_pending`，即使 `available=false` 也要轮询首次任务和允许取消。`unsupported` 表示不支持的部署拓扑，`key_mismatch` 表示无法读取密钥或仓库身份验证失败，其他存储问题为 `storage_unavailable`。不得据此替换原密钥。
- 下载恢复密钥、执行恢复和启用副本须携带显式受信 Origin，允许 HTTP 和 HTTPS，来源不符或管理员密码错误返回 403。只记录操作人和任务信息。未确认密钥、设置批次已变更或任务正在运行时，启用返回 409。
- 加密的 `setup` 记录首次设置标识。首次任务用候选策略采集，复用发布前的全量回读并检查迁移版本。手动恢复点发布后，原子写入 `policy` 完成首次设置。失败或取消时未提交的策略不生效。既有仓库无需补写 `setup`。

## 恢复点范围与存储绑定

- 策略、摘要和手动请求共用 `mode`。无类型的历史数据按 `independent` 处理，截图和构建开关按清单解释。新策略默认都关闭。轻量点 `lightweight` 的对象索引为空，导出、预检和回滚均不读取在线对象。两类自动点共享日、周、月保留规则，轻量点不阻止密文回收。
- 恢复清除历史存储设置。轻量切换前重新核对配置，默认将当前存储项写入候选库，保留派生文件引用。`RestoreStatus.storage_target` 只显示脱敏位置，`BackupOverview.can_rebind` 由新库内一次性标记决定。单次重新接入只豁免已有资源的驱动或桶限制，其他设置校验继续执行。先排空在途写入，再使用候选配置读写并删除独占探针，验证成功才在同一数据库事务中消耗标记和写入配置。
- 飞牛本仓轻量点的加密索引可包含 `local_binding`，只有实例及版本编号。预检核对私有登记后返回脱敏的 `historical_target`。执行时显式选择 `use_historical=true` 才验证旧目录并固定该版本，跳过当前连接复制。外部包或无登记时拒绝选择，启用阶段不可换目标。
- `OBJECT_STORAGE_LOCAL_ROOT` 只由部署侧配置。私有卷保留缓存、密钥和暂存。分卷 Lite 的 `restore-settings.json` 在私有版本中记录对象版本，独立恢复刷盘后保存私有对象清单，试运行复核配对标记、文件大小与摘要。轻量恢复默认指向当前版本。只有私有卷的 `.wp-active.json` 提交后组合才生效。未确认的挂载不得创建或删除对象。
- 确认放弃逐条复核失败任务中记录的摘要与工作空间，历史副本标记 `history_kind=missing_confirmed`，历史附件标记 `status=missing_confirmed`。只豁免相应记录，其他同名引用仍纳入独立备份。

## 维护和发布边界

- `app.state.backups` 管理单进程任务，独立线程处理数据库工具、对象读取和同步文件 IO。仓库用系统文件锁串行化变更及离线读取。多副本部署不启用该功能。
- 在线预复制后进入短时维护。拒绝新的 API 业务写请求并返回 503 `BACKUP_IN_PROGRESS`，保留进度查询、取消和内部 Worker 回执。等待已有写操作和活跃任务完成。每次新增后台业务队列或持久对象路径时，维护 [数据库快照适配器](../../../backend/app/db/backup.py) 的排空检查、引用枚举和排除项恢复逻辑。
- PostgreSQL 使用只读可重复读事务和 `pg_export_snapshot()`，SQLite 读取在线备份副本。只接受摘要和大小匹配的文件。S3 缺失时只读查找历史本地文件与字体旧桶，禁止在备份过程中触发迁移写入。
- `wp-backup-v1` 仓库以密钥认证身份。加密文件由 WPB1 文件头、12 字节随机 nonce、AES-GCM 密文和 16 字节标签组成。关联数据绑定用途。数据库和索引完整写入、校验后原子发布 `.meta`。清理核对 `snapshot-catalog` 以及每个恢复点的 `meta/index/db`，只有明确撤销的独占密文进入加密 `pending-gc`。至少间隔 24 小时且重新确认无引用才回收，不按目录扫描结果推断孤儿。
- 策略、调度日期、恢复点和最近任务写在仓库内。重启后不自动续跑中断操作。只在成功的定时任务后执行过期策略，时间按平台时区计算。手动恢复点由管理员维护。

## 可移植恢复点和 Lite 切换

- 包为仅存储模式的 ZIP64。仅包含密文身份、同一恢复点的数据库、索引、元数据和按摘要去重的对象。打包使用仓库锁，下载从私有临时文件流式提供。导出或恢复会话超时、重启、登录会话不匹配时返回 410。包上限 512 GiB，分片或包超限返回 413。导入只接收白名单普通文件，拒绝链接、重复路径、异常大小和多余对象。
- `BackupOverview.restore_session_id` 仅对原登录态可见。恢复与备份共用任务互斥，恢复会话独立于仓库。上传密钥只保留在内存中。执行时重新认证恢复点并复核预检绑定。不会将外部密钥写入目标仓库。PostgreSQL 使用离线恢复。
- 标准 Lite 由 `app.scripts.lite_supervisor` 监督整组服务，部署入口内部传递数据卷与试运行标识。切换时先停写排空，持久化待切换编号，再停旧服务。候选服务只开放探针并延后后台任务。Backend、Runtime、Renderer 和网关就绪后原子提交活动指针，120 秒内未就绪、退出或未提交即重启均回退。概览中 `restore_id` 和 `restore_result` 记录最近一次结果。原实例登录会话在新库中已清空。

离线工具仍可独立使用。参见[操作指南](../../deployment/operations/application-backup.md)。
