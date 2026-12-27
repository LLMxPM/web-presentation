# Backend 排障

## 数据库连接失败

检查 `DATABASE_URL`、数据库网络、账号权限和 Alembic migration。生产环境如果 migration 失败，应先确认平台镜像内是否包含当前数据库 `alembic_version` 指向的 revision 文件。

## 数据库连接池等待超时

HTTP 请求日志中的 `event=db.pool.timeout` 表示请求等待借用连接超时，接口返回 503 和 `DATABASE_UNAVAILABLE`。后台循环保留原事件名，两者都可按 `db_error=pool_timeout` 筛选。即使关闭访问日志，也可以从 HTTP 错误记录的 `method`、路由模板 `path` 和 `request_id` 定位请求。

检查 `pool_size`（常驻容量）、`pool_checked_out`（借出连接数）、`pool_overflow`（当前额外连接数）和 `pool_timeout_seconds`（取连接等待上限）。这些值在异常处理时采集，部分连接可能已经归还。`duration_ms` 记录 HTTP 请求开始到捕获异常的总耗时。`DATABASE_CONNECT_TIMEOUT_SECONDS` 在 SQLite 下控制锁等待，调整它不会延长连接池取连接的等待上限。

优先排查同一请求持有连接时又申请独立会话，以及文件传输或远程调用期间未结束的读事务。Editor 和 External API 的页面截图读取复用鉴权会话查找历史映射，解析好文件键、名称和内容身份后通过 `commit_end_read` 归还连接。文件读占用仍由响应保持至传输结束。

## Redis / 运行态不可用

运行态按 `REDIS_URL` 选择后端：`redis://`、`rediss://` 走真实 Redis；`memory://<name>` 走进程内适配器（SQLite Lite 的正式形态）。先看后端类型是否与部署形态一致：`/readyz` 的 `runtime_state_backend` / `runtime_state_ephemeral` 与 `/metrics/runtime-state` 能直接回答，且不会泄露连接串。

- 进程内后端：不存在"连接失败"，表现为容器重启后临时预览与构建运行态失效。用户侧动作是重新打开预览或重新触发构建；`rt_` 开头的临时预览返回 `PREVIEW_ARTIFACT_UNAVAILABLE` 一类失效提示，数字 Release 仍从主库回源。
- 进程内后端报容量不足（`RUNTIME_STATE_CAPACITY_EXCEEDED`）：`/metrics/runtime-state` 的 `approx_bytes`、`max_bytes`、`capacity_rejections` 可确认是否命中预算。容量随 TTL 与清扫回收，可稍后重试；反复出现时减少模板或页面中的大体积资源。
- 真实 Redis：检查 `REDIS_URL`、密码、网络与 `REDIS_KEY_PREFIX`，并确认 `memory://` 没有被误配到 PostgreSQL 部署（启动校验会直接拒绝该组合）。

`memory://` 只承载可丢弃临时态。AI run/HITL 与截图任务租约都不依赖它；截图重复、卡住或恢复问题应优先检查 `page_screenshot_jobs` 的状态、`worker_id`、`lease_expires_at` 和心跳。资源比例回填任务的领取与迟到结果围栏同样只依赖数据库列，不受运行态清空影响。契约与边界见 [运行态存储适配器](./runtime-state-adapter.md)。

## Runtime 调用失败

检查 `RUNTIME_BASE_URL` 是否是 Backend 访问 Runtime 的内网地址，`RUNTIME_PUBLIC_BASE_URL` 是否是浏览器访问地址。生产同域 Gateway 模式下，两者通常不同。

## AI 设置无法解密

`AI_SECRET_ENCRYPTION_KEY` 必须长期保存。更换该值会导致已有用户模型凭证密文无法解密。生产环境不要临时重生成该密钥。

## AI run 行为异常

优先使用只读诊断 CLI 查看 run、事件、消息、工具调用和 requirement 状态。不要直接修改运行态表，除非编写了限定范围的一次性维护脚本。

排查顺序：

1. 用 `--run-id` 查看单次 run 的状态、错误信息和事件序列。
2. 用 `--session-id` 查看会话消息、该会话下所有 run 和当前 active run。
3. 检查 `ai_agent_requirements` 是否存在未处理的 pending requirement。
4. 检查 `ai_agent_tool_calls` 的 input/output 是否完整，是否存在工具返回无法 JSON 序列化的对象。
5. 检查 `message_history_json` 是否为空，尤其是继续 paused run 时报错时。
6. 如果需要看模型供应商请求，临时开启 LLM HTTP trace，并在分享前脱敏。

## AI 工具确认卡住

确认当前 run 是否仍处于 `paused`，pending requirement 的 `tool_call_id` 是否和前端提交一致。前端提交 HITL 时必须携带 Backend requirement 中的 `tool_execution`；Backend 会以数据库 payload 为准合并，避免前端覆盖服务端事实。

如果 requirement 已 resolved 但前端仍显示确认面板，优先检查 Editor 是否正确回放 `ai_agent_run_events`，不要直接重放工具调用。

## AI 继续运行报 message history 为空

继续 paused run 依赖 Pydantic AI message history。正常情况下 Backend 会在 history 为空时重建最小 deferred 上下文。如果仍报 `Tool call results were provided, but the message history is empty.`，需要保存诊断 JSON，检查 run 输入 payload、pending requirement 和 deferred tool call 是否缺失。

历史坏数据不要通过诊断 CLI 修复，应编写限定 `run_id/session_id/user_id` 的一次性维护脚本。

## AI 工具详情 input 为空

同一工具可能先收到空 args，再收到完整 args。平台事件合并时应以后到的非空 args 补全工具详情。排查时同时查看事件序列和 `ai_agent_tool_calls`，确认是展示层回放问题还是持久化数据缺失。

## AI reasoning 显示异常

后端已投影的 `reasoning.delta` 是优先事件。流式正文中的 `<think>` / `<reasoning>` 只作为兼容入口，前端解析状态必须绑定到具体 run 或 member run，并在 `run.started`、`model.request.started`、暂停和终态时清理，避免未闭合标签污染后续输出。

## ask_user 回放失败

`ask_user` 使用结构化 JSON。前端不再兼容旧项目符号文本；如果历史 requirement 缺少结构化字段，应作为历史坏数据处理，不要扩展前端继续兼容旧格式。

## 截图或构建失败

先区分 Backend 任务创建失败、Runtime 执行失败和产物上传失败。常见原因包括页面源码运行错误、资源缺失、Runtime 服务不可达或令牌 audience 配置不一致。
