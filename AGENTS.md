<!-- 文件功能：仓库级开发协作说明文档，约束开发者与智能代理在 web-presentation 中的模块边界、编码规范、测试要求和文档维护方式。 -->
# AGENTS.md

本文档面向在 `web-presentation` 仓库内工作的开发者与智能代理。目标是让 Backend、Editor、Runtime、AI 工具体系和部署文档在同一组约束下演进，避免接口漂移、运行态耦合和重复元数据。

## 1. 基础协作规范

- 使用中文进行协作、提交说明和项目文档编写。
- 单个代码文件应控制行数；当文件职责过多、分支复杂或测试难以聚焦时，优先拆分模块。
- 每个源代码文件开头应包含文件功能描述，Markdown 文件除外。
- 为函数补充中文注释，优先解释职责、输入输出和关键约束，避免重复代码字面含义。
- 前端使用根目录 `pnpm` workspace（唯一 `pnpm-lock.yaml`）管理根工具链、`editor` 与 `runtime`；Python 侧使用根目录 `uv` workspace（唯一 `uv.lock`）管理 `backend`、`renderer`、`packages/render-contracts`，虚拟环境默认在仓库根 `.venv`。
- Python workspace 成员使用独立顶层包名：Backend 为 `app`，Renderer 为 `wp_renderer`，契约为 `render_contracts`；新增成员不得依赖启动目录或 `sys.path` 注入消除重名。
- 项目通常已经启动。启动/重启/停止服务、确认运行态、准备 E2E 环境、选择测试或运行全量门禁时，优先调用 `dev-start-test` skill（[SKILL.md](./.agents/skills/dev-start-test/SKILL.md)），按技能中的脚本与测试矩阵执行；不要重复启动服务，也不要在本文件复制操作细节。
- 可能存在用户未提交改动；不要回滚、覆盖或格式化无关文件。
- ORM 时间列统一使用 `app.db.types.UTCDateTime`，显式取时使用 `utc_now()`；历史无时区值直接补 UTC。Editor 时间解析复用 `parseApiDate()`，展示时区以 Backend `APP_TIMEZONE` 为准，详细规则见 [`docs/developer/backend/time-handling.md`](./docs/developer/backend/time-handling.md)。
- 视频、无损音频和设计源文件按根目录 `.gitattributes` 使用 Git LFS 管理；新增未覆盖且大于 10 MiB 的二进制文件时，先判断是否应入库，再补充精确 LFS 规则。不要提交依赖包、构建产物、缓存或可重新生成的大文件。

## 2. 仓库定位

`web-presentation` 是面向 AI 演示文稿创作的平台集成仓库，不是单一前端项目。平台面向 PPT、图文卡片、报告页等内容形态，把页面内容代码化，并围绕资源、组件、主题、样式和 Runtime 能力进行抽象复用。

当前仓库负责：

- 维护 Backend、Editor、Runtime、Renderer 的模块边界与接口契约。
- 承载平台级数据模型、AI Agent、工具规格、页面渲染与预览构建链路和部署模板。
- 原生承载 `runtime/` 演示文稿运行时服务（Vue 3 + Vite）。
- 沉淀开发、测试、部署与 CI/CD 协作规则。

面向外部桌面 Agent 的 CLI、专用同步 API Client 与配套 Skill 维护在同级独立仓库 `web-presentation-cli`，独立 MCP 服务维护在 `web-presentation-mcp`（待完成状态）；本仓只维护它们依赖的 Backend `/api/v1` External API v1 契约和集成文档。

当前新功能交付范围不包含 MCP 服务及其客户端、工具和端到端验证；不得因 MCP 尚未实现阻塞主仓或 CLI 功能验收。External API 契约仍须保持准确，并记录 MCP 后续接入时需要适配的变更；只有用户明确将 MCP 纳入某次交付时，才增加相应交付门槛。

当前已落地登录、多用户隔离、工作空间/项目/页面管理、资源库、组件库、主题库、样式库、AI Agent 会话、工具确认、预览、截图、构建和容器发布；跨项目资产治理、Dashboard、项目/页面使用关系运营视图和 Runtime 反向回传仍在建设中。

## 3. 目录职责

### 顶层目录

- `README.md`：面向最终用户，说明产品定位、核心能力、典型流程、部署入口和文档导航。
- `AGENTS.md`：面向开发者与智能代理，说明仓库内修改边界、编码规范、测试要求和文档维护规则。
- `.agents/skills/`：仓库级智能体技能；`dev-start-test/` 维护本地启动、停服、测试选择、E2E/全量准备与排障经验，入口为 `SKILL.md`。
- `docs/`：承载平台文档中心，按 `user/` 用户文档、`deployment/` 部署文档、`developer/` 开发文档和 `assets/` 图片资源拆分；未实施规划与发布检查位于 `plans/`，历史治理归档位于 `archive/`。
- `deploy/`：交付部署配置中心；`deploy/compose/` 为 compose 模板，`deploy/docker/` 为平台/lite Dockerfile、nginx 与 entrypoints，`deploy/scripts/` 为备份恢复脚本。
- `tests/`：承载根仓跨模块契约测试和 E2E smoke。

### backend/

Backend 是平台控制面，负责用户、权限、工作空间、项目、页面、资源、组件、主题、样式、AI Agent、预览 artifact、构建任务和产物托管。

开发约束：

- 新增 Python 代码时按 `api/routes`、`schemas`、`models`、`repositories`、`services`、`ai` 等现有分层放置，不要把路由、模型、仓储和业务逻辑写进同一个文件。
- 新增或调整接口契约时，先明确路径、入参、出参、权限和错误语义，再联动 Editor、Runtime 或测试。
- 工作空间角色、动作和可见性以 `services/workspace_access.py` 为准。新增内容端点在 `api/workspace_actions.py` 或 External operation 中登记，按真实对象归属鉴权。涉及协作覆盖写时复用 `services/edit_revision.py`，后台提交点须同时覆盖撤权与迟到结果。试用开关只控制新增授权，不能绕过已有角色检查。
- HTTP DTO 修改后运行 `pnpm run codegen:editor-api` 和 `pnpm run test:contracts:generated`；已迁移的 Editor 核心实体不得退回手写镜像。组件 previewSchema 结构以 `component_preview_schema.v1.json` 为单一源，联动生产校验、`codegen:preview-types` 与三端共享正反例。
- 涉及资源、组件、页面源码和 previewSchema 的导入能力时，必须经过 Backend 侧边界校验。
- 数据库方言与并发边界统一收口在 `backend/app/db/`：写冲突退避重试走 `db/retry.run_with_write_retry`，事务边界技巧走 `db/tx`（`commit_end_read` / `acquire_admission_lock` / `row_locks_hold_until_commit`），写锁探测走 `db/locks.holds_write_lock`，部署形态判定走 `db/profile.resolve_deployment_profile`。后台任务认领的时序唯一实现在 `services/durable_job_lease_service.claim_rows_by_cas`：领域服务只提供候选查询、CAS 语句工厂和列名词汇，不得自行写「加锁读候选 → CAS → 提交」循环；`with_for_update(skip_locked=True)` 只允许出现在该文件内，方言分支只允许出现在 `app/db/`。`ai/`、`services/`、`rendering/` 不得自行手写 `except OperationalError` 重试循环、下钻 `driver_connection`、比较 `dialect.name`，或按 SQLite 特殊性写分支；`backend/tests/unit/test_db_adapter_layer.py` 是这些边界的防漂移门禁。注意 SQLite 方言会静默丢弃 `FOR UPDATE`/`SKIP LOCKED`（编译成普通 SELECT），需要两侧都真正生效的互斥只能用条件 UPDATE（CAS）或单行 UPDATE 表达；`SKIP LOCKED` 只在「加锁读与 CAS 写处于同一事务」时才真正减少无效竞争。
- Backend 默认项目配置模板由 `backend/app/config_templates/` 自身维护；不要在 Backend 运行时代码中直接读取 `runtime/public/config/`。Runtime 自带的 `public/config/*.config.yaml` 仅作为 Runtime 独立运行和本地 fixture 使用，根仓契约测试只约束两侧模板入口和必要结构。
- 涉及 Pydantic AI 新特性或不确定用法时，先查阅官方文档再确定实现方式。
- 独立备份导出保持现有密文和单恢复点引用闭包。轻量回滚只保留数据库、密钥和对象引用，不读取对象正文，不回填历史存储凭据。飞牛原对象目录只允许在本仓预检匹配私有登记并显式确认后接入。回收只处理明确撤销且延迟复核无引用的密文。恢复只写新目录或隔离新库，禁止自动跳过缺失文件或清理线上对象。Lite 数据库与对象版本由 `app.scripts.lite_supervisor` 切换，托管备份密钥留在卷根。新增后台任务须遵守试运行门禁，业务启动与迁移不可绕过活动版本指针。参见[备份契约](docs/developer/backend/application-backup.md)。

### backend/app/ai

AI 目录承载 Pydantic AI 智能体、平台自有会话运行态、工具注册、工具披露、上下文构造和用户级 AI 配置。工具实现使用平台自有工具对象，再由 Pydantic AI runner 装配为运行时 Tool；新增运行态能力应落在平台运行态表和 Pydantic AI runner 上。

AI 聊天供应商目录从 Models.dev 同步到本地缓存，但供应商级和模型级 `npm` 只能通过服务端白名单映射到已经实现的原生 `protocol_key`，不得动态加载 SDK、手写覆写 SDK 私有方法或增加运行时 adapter 覆盖。当前运行 OpenAI Responses（`@ai-sdk/openai`、`openai_store=False`）、Anthropic Messages（`@ai-sdk/anthropic`）、Chat Completions、OpenAI-compatible、OpenRouter、Google（原生 `GoogleModel`/`GoogleProvider`）及已落地原生兼容协议，暂不使用 Bedrock；模型级声明了未实现协议的记录不会进入模型目录。模型配置保存最终模型级协议，连接配置区分 `endpoint_mode`（`follow_default` / `fixed`）与 `credential_origin` 漂移保护，`follow_default` 读取模型级 `provider.api` 或目录默认地址并对 Google `/v1beta`、Anthropic `/v1` 做确定性去后缀映射，`fixed` 原值透传；目录规则指纹变更时会跳过周期缓存与 `304` 触发全量更新及快照离线重投影。Chat 与图片生成使用独立表、接口、凭证和绑定；图片能力以代码注册表为单一事实源，不参与 Models.dev 同步。

聊天助手槽位只保存模型绑定，不保存推理策略或 input/output token 预算。新 Run 输入预算采用当前模型 input limit，输出预算统一封顶 32K；主对话推理策略和缓存统一通过 Pydantic AI `ModelSettings`（`thinking`/`cache`）表达，仅直连官方 OpenAI Responses、OpenRouter、Anthropic Messages 默认开启 `cache=True`，历史压缩与图片理解统一走低推理设置（`thinking=False`，不启用缓存）；阿里云 DashScope（`alibaba` / `alibaba-cn`）在参数装配层保留 `enable_thinking` 作为待上游支持统一 `thinking` 后移除的唯一过渡例外，Ollama 暂仅开放自动档；前端仅在 `supports_explicit_disable=true` 时开放“关闭推理”。HTTP Trace 统一注入 `httpx2.AsyncClient` 并脱敏 Google/Anthropic/OpenAI 凭证。

AI run 排障优先使用只读诊断 CLI：

```powershell
uv run --project backend python -m app.scripts.diagnose_ai_run --run-id <run_id> --format summary
uv run --project backend python -m app.scripts.diagnose_ai_run --run-id <run_id> --format json
uv run --project backend python -m app.scripts.diagnose_ai_run --session-id <session_id> --format summary --output .tmp/ai-session-diagnostics.txt
```

该脚本从根仓运行时会自动补读 `backend/.env`，但不会覆盖已存在的环境变量。它只查询 `ai_agent_*` 表，按 run 或 session 输出状态、事件序列、工具调用、pending/resolved requirement、消息摘要和 Pydantic AI `message_history_json` 摘要；不得在脚本中修改 run、requirement、tool call 或 Redis 状态。`run_id/session_id` 不存在时应返回非 0 退出码。需要修复历史坏数据时，应另写限定范围的一次性维护脚本，不要扩展诊断 CLI 做写操作。

`backend/app/ai/tool_specs.py` 是智能体工具目录、工具组、风险级别、确认要求、上下文要求、调用格式与返回示例的单一事实源。新增、删除或调整智能体工具时必须先更新该规格，再由规格派生：

- `agent_catalog.py`
- `tools/disclosure.py`
- 组件管理工具注册
- `/ai/agent-catalog`
- `/ai/agent-configs`
- Editor 中展示给用户的工具说明和 `agent_guide`

不要在其它文件复制第二份工具清单、工具分组或返回示例。调整工具参数、确认要求、风险级别、上下文要求或返回结构时，应同步更新防漂移测试。

内容助手是工作空间级智能体，固定装配少量通用业务工具和特殊工具。`get_operation_guide` 从 `tool_specs.py` 返回参数 Schema、约束与示例，真实写入始终按当前用户权限、工作空间归属和业务 Schema 校验。`validate_entity` 用于独立检查当前或候选页面/组件代码以及预览资源差异；页面和组件的创建、源码更新由写工具自动校验，不应重复调用。`CodeCheckService` 和组件校验服务继续保留完整内部结果，模型侧写入/修改结果与页面/组件 `validate_entity` 只返回有界精简校验文本；需要上下文时使用相同目标和候选 mode 调用 `validate_entity(detail=true)`，资源差异预览保持结构化 envelope。内容助手不得注册永久删除能力；项目、页面、组件、资源、主题和样式支持归档，单项归档免确认，两个及以上同类型目标必须动态确认并以整批原子语义执行，项目归档不得级联归档页面、路由或工作空间共享资产。主题写工具只允许维护 key、name、description 和色板，不得暴露 Logo 或字体配置。

内容助手会话只绑定工作空间；`AiAgentSession` 保存后续 Run 使用的焦点模式和项目工作集偏好，`AiAgentRun` 的 workspace/project/page/component/source 是本轮不可变焦点快照。路由切换不得修改活跃 Run，确认恢复、外部任务续跑和图片任务必须沿用原 Run 的焦点与工作集。默认上下文只注入工作空间、焦点、工作集、画布尺寸和基础字号；页面源码、完整样式和建议列表通过通用查询工具按需读取。

Editor 和 Backend 只公开 `agent-coordinator` 一个内容助手，不再登记组件助手、资源助手或自委派子运行。组件移除统一使用归档语义，不得重新引入 `delete_component` AI 工具。

页面创建与结构化编辑属于重资源写工具：必须通过 `ai_page_mutation_jobs` 持久化队列执行，不能在 Pydantic tool 调用中直接并发运行 Runtime/远程渲染。领域 Job 持有执行租约，终态写穿到 `AiAgentExternalTask`；页面工具的 deferred result 由统一 `ai-external-task-coordinator` 认领 `AiAgentExternalBatch` 自动恢复，不存在第二套页面 Batch 续跑路径。修改该流程时必须同时检查租约、取消、页面版本复核、SSE `waiting_external` 状态和自动续跑测试。截图任务与页面渲染诊断统一走 `render_requests` → 远程 Renderer；Backend 不安装 Playwright/Chromium，任何新增浏览器执行都必须派发到受信 Renderer Worker，不能在 Backend 进程内自行启动浏览器。

页面诊断附图沿用同一 attempt 和公共 `validation_screenshot_publisher`：先诊断再捕获，图片失败不能覆盖已完成的诊断；新建任务复用持久化候选编码，发布前复核最终源码、依赖、资源和运行上下文。临时图片只传内部引用，模型/External API 只返回有界 `ready/pending/skipped` 描述，不能暴露存储键、票据或图片字节。独立校验保持只读且不默认产图。

页面、图片和组件重任务统一登记到 `ai_agent_external_batches` / `ai_agent_external_tasks`：同一模型 step 整批封口、全部任务终态后只续跑一次。组件创建、组件源码 edits，以及修改 `preview_schema` / `component_type` 的操作必须进入组件外部任务；名称、摘要等轻量元数据、发布和归档保持同步。页面/图片领域 Job 状态变更必须同事务写穿统一 Task，`synchronize_external_task_states` 只作崩溃对账兜底。`waiting_provider` 以 `next_poll_at` 为合法存活依据，不占用 Worker 租约；`resolving` Requirement 必须对应持有有效租约的 `resuming` Batch。模型历史成功消费结果后应清空 Task 完整 `result_json`，仅保留摘要和消费时间。

后台 Batch 自动续跑必须把 `AgentRunWriteFence` 传播到 Pydantic 工具、成员委派、独立 Session 和后续持久化任务入队；任何续跑期间产生的数据库提交都必须在同一事务内复核围栏。动态工具只有在对应运行时执行器已经装配时才能向模型披露。成员页面任务必须分别保存命名空间工具调用 ID 与 Pydantic deferred 原始调用 ID，避免事件投影和结果回灌互相污染。

普通智能体 Run 使用应用级进程内后台管理器执行，必须先持久化 Run，再用独立数据库 Session 执行 Pydantic AI；SSE 只允许回放和订阅事件，客户端断开不得取消 Run。该能力不承诺 Backend 重启恢复，进程退出应把仍在执行的普通 Run 收敛为 `AI_RUN_PROCESS_STOPPED`；页面变更、图片生成等 external job 的领域执行走各自持久化租约队列，模型续跑统一走 `AiAgentExternalBatch`。

### editor/

Editor 是创作工作台，负责登录、工作空间、项目、页面、组件、资源、主题、样式、AI 侧边栏、账户 AI 设置、预览 iframe 和构建入口。

开发约束：

- 所有 Editor UI 新增、重构和视觉修复必须遵循根目录 [`DESIGN.md`](./DESIGN.md)；涉及 Token、标题栏、滚动、分栏、定位、组件边界或响应式行为时，以该文件作为项目级单一规范。
- 新增前端能力时，按现有习惯拆分视图、组件、组合式逻辑、状态和 API 请求层。
- UI 变更应优先复用 `components/ui`、`components/project`、`components/agent` 等现有组件和交互模式。
- 账户 AI 设置页应展示面向 Agent 的完整工具说明，包括当前生效说明、系统默认说明、参数 JSON Schema、调用示例、返回示例、上下文要求与运行时披露组。
- 工具调用契约和返回示例是系统只读信息；用户只允许编辑智能体描述、智能体提示词、工具说明和工具提示词。

### packages/

`packages/render-contracts/` 是远程渲染纯契约 Python 包，不依赖 Backend、ORM、Runtime 或 Playwright。

开发约束：

- 只维护协议版本、错误码、执行请求/回执/结果 Schema、接入票据与 JSON Schema；不要引入业务逻辑或 HTTP 客户端。
- Python DTO 与 `schemas/*.json` 双份事实源必须同步修改，并补充对拍/往返测试。
- 契约破坏性变更必须同步 Backend `services/rendering`、`renderer/` 调用点与 `web-presentation-cli`、`web-presentation-mcp` 消费者。

### renderer/

`renderer/` 是独立远程渲染执行服务（单槽异步 Playwright Chromium），不连接业务数据库。

开发约束：

- 不导入 `backend/app`；页面布局分析脚本由 `wp_renderer/engine/page_render_*.py` 与 `layout_scripts.py` 统一维护，不得复制多份。组件远程渲染诊断协议保留在契约与 Renderer，内容助手业务入口本迭代不调用。
- 控制 API 使用服务身份凭证；浏览器网络不能访问控制 API。凭证缺失/空文件必须 fail-closed。
- 每 attempt 新建 Chromium 与 Context，不跨请求复用；禁止对 Playwright asyncio Task 直接 `cancel()`。
- Renderer 交付镜像使用 tini 作为 PID 1，负责信号转发和浏览器孤儿回收；生命周期演练须检查存活进程、僵尸进程、临时产物及槽位全部释放。
- 改动执行、取消、期限或产物协议时，同步更新 `packages/render-contracts` 与 Backend 协调器测试。

### runtime/

`runtime/` 是平台原生页面/演示文稿运行时服务（基于 Vue 3 + Vite），负责幻灯片页面渲染、组件预览、画布缩放、截图诊断、导出与构建执行。

Runtime 负责：

- 基于 Vue/Vite 的页面预览、组件预览、截图、诊断和构建。
- Runtime 的 Vite server 和动态构建工具属于生产执行依赖；镜像必须通过生产依赖裁剪后的真实启动验证。
- 维护 `src/runtime-kit/manifest/runtime-kit.manifest.json`，作为 Backend 校验页面源码、工作空间组件源码和 previewSchema 可导入能力的公开清单。
- 提供版本化 `@runtime-kit` 公共能力，供页面源码、工作空间组件和 AI 生成内容使用。

Runtime Kit 约束：

- 清单项必须使用 `<ExportName>.v<整数版本>` 命名，并指向带 `.vN` 的公开 import path。
- 页面源码、工作空间组件源码与 previewSchema 不允许引用未带 `.vN` 的 `@runtime-kit` 公开路径。
- Runtime 二次导入门禁统一维护在 `runtime-kit-import-policy.mjs`，预览、构建与诊断必须复用并检查 alias 展开后的路径；显式空快照或无法核实的本地清单不得放行。目录披露开关不影响仍在 exports 中的历史导入。
- 需要不兼容演进时新增 v2/v3 文件，不修改仍被依赖的旧版本文件。
- Runtime shell 内部组件、component-preview 宿主页及其辅助类型/组合式能力、PDF 导出、侧栏/缩略图、Toast 与 ErrorBoundary 不应通过 `@runtime-kit` 暴露给页面源码、工作空间组件源码或智能体能力目录。

页内编排与放映约束：

- `usePageScene.v1` 是唯一页内编排入口；每页一个声明，内部登记多条 `visual`/`task`，只正向播放并按实际完成聚合。旧页内时间轴、`core/motion` 采样链、`Asset*.v2`、旧的同步音效入口、`PageMediaSession` 与 Presenter v4 已删除，不得重新引入兼容层或运行时 fallback；`useAudioCue.v1` 与 `AssetModel.v1` 是当前唯一实现，不保留历史版本分支。
- GSAP 只能通过 Scene 受管门面使用；页面与工作空间组件直接导入 GSAP 核心包或插件（DrawSVG、SplitText、ScrollTrigger 等）由 Backend 依赖解析、远程预览与构建/诊断插件共同拒绝。
- 放映配置为 schema 4，翻页模式只有 `manual`、`timer`、`scene_end`，配合 `delay_ms`、`completion_delay_ms` 与 `loop`；数据库升级强制迁移既有项目与路由配置，已删除模式改为手动并清理旧字段，不增加运行时兼容层。不存在暂停、定位或任意时刻状态重建，保持/释放只抑制自动翻页。Backend DTO 与 Editor 配置表单必须同批修改。
- 自动媒体必须由页面用 `createSceneMediaTask.v1` 显式接管并经窗口 AudioBus 发声；同页最多一个自动发声主媒体。静态执行上下文不创建 Scene、不发声、不推进 Mixer，静态呈现由 `useStaticPresentation.v1` 独立声明，详见[独立静态呈现](./docs/developer/runtime/static-presentation.md)。

多部署 / 多副本约束（与代码保持一致，禁止只改文档宣称）：

- **私有文件与预览源站**：浏览器与 Renderer 浏览器使用 artifact 预览票据 P 读取素材，Runtime / 构建 Worker 使用内部服务票据 S 回源，不得混用端点或恢复 public fallback。默认 `PREVIEW_ORIGIN_ISOLATION_ENABLED=true`，用户 HTML 在 `RUNTIME_PUBLIC_BASE_URL` 的独立主机名执行；受信私有部署可显式设为 `false` 使用同主机名，此时用户代码共享业务源站权限，不能宣称仍有源站隔离。Backend 预览入口仅返回可信桥接宿主页，业务 Cookie 保持 host-only，隔离部署的预览域不得加入业务 CORS。开关不关闭预览/构建票据、文件鉴权或消息来源校验。文件鉴权先于缓存、304、HEAD 和 Range；截图内容 URL 绑定 hash，旧可变 key 仅按 latest 兼容。
- **Runtime 角色**：`preview` / `build` / `check` / `all` 由 `runtime-role.ts` 与 `vite.config.ts` 真实注销端点；分角色 compose 见 `deploy/compose/compose.runtime-roles.yml`。角色独立执行预算与健康输出以 Runtime 插件为准，不得把死配置写成已达成门槛。
- **构建 attempt 围栏**：产物提升必须匹配 Job 当前 `attempt_id`（INV-5）；租约过期/回收一律作废 attempt，禁止迟到上传提升旧产物。
- **检查指纹缓存**：`CodeCheckFingerprintBuilder` 覆盖源码、依赖版本、引用资源身份、Runtime Kit 清单执行投影 hash、主题/字体与规则版本；目录文案排除，公开入口、预览 Schema、引擎及未知字段保留，Python/发布脚本使用共享 fixture 对拍。新增会影响检查结果的输入必须进指纹，否则缓存会返回陈旧结果。截图/诊断身份只收会改变静态像素的输入：模型资源、静态相机/海报声明和海报资源身份必须纳入；源码闭包仍整体参与 hash，播放进度、运行期回调实例与 Scene/Deck 状态不进入身份。捕获策略由 `render_contracts.screenshot.CAPTURE_POLICY_VERSION` 统一驱动 Backend 指纹/请求和 Renderer 能力，静态出口不得通过推进 Scene、媒体或 Mixer 取帧。路由目录不进入截图身份：页码、总页数与目录文字由 Runtime 在捕获时按 artifact 路由配置单点解析，重排、新增、删除或隐藏路由都不使旧截图过期，需要正确页码时在捕获侧校验。`page_render_identity` 只在页面闭包引用 `vue-router` 或 `useCurrentPage`/`useRouteCatalog`/`usePageNavigation` 时把页面自身的 `page_metadata`（标题/备注）纳入身份；`transition`/`advance`/`playback` 与模块入口不渲染的 `app` 展示字段不得进入身份。页码分配是 Runtime 单侧实现（`runtime/src/core/utils/page-numbers.ts`），`tests/fixtures/route-page-number-cases.json` 只约束 Runtime，Backend 不得再复刻第二套算法。
- **签名密钥环**：多 Backend 必须共享同一 RS256 私钥（`signing_identity`）；轮换期 JWKS 同时公布新旧钥；预览/服务令牌固定 `algorithms: ['RS256']` 且要求 `exp`。摘除 Renderer Worker 前必须跑 `python -m app.scripts.check_render_worker_removal`。
- **预览版本**：镜像生成并携带 `.runtime-build-id`（Runtime 执行输入与根锁文件 hash），同版副本共享发布身份，`RUNTIME_INSTANCE_ID` 只作观测。Backend 对预览签名票据绑定版本，Runtime 通过版本化 Vite base 检查 HTML/模块/CSS/HMR；不得退回只依赖人工请求头或副本缓存。交付镜像缺构建身份必须拒绝启动。平台内部 Backend、Runtime、Renderer 等服务不保证不同发布版本混合部署正常运行；升级时排空旧服务并切换同版服务，无需为新功能安排内部服务混版组合测试。历史混版证据只说明当时的固定样本结果。
- **普通 AI Run**：产品承诺「会丢」；新实例通过 `ai_agent_process_owners` 的 UUID/心跳租约和 `process_reaper` 独立 CAS 收敛，普通执行与工具写入传播进程写围栏；禁止凭模型事件空闲时间扫杀活跃 Run。paused、waiting_external 与未完成外部 Batch 交接由原协调器维护。历史未登记 owner 仍按 hostname/PID 启动过滤，跨容器历史遗留使用 `force_cancel`，升级前排空旧实例。

## 4. 测试与验证

测试命令、入口语义、按改动范围选择测试、E2E 数据与端口纪律、全量门禁、专项验证矩阵和交付前验证统一维护在 `dev-start-test` skill（[SKILL.md](./.agents/skills/dev-start-test/SKILL.md) 与 [testing-matrix](./.agents/skills/dev-start-test/references/testing-matrix.md)）。完成改动后必须按该技能选择最小充分测试集，并在最终说明中写清楚已运行和未运行的测试。

## 5. 文档维护规则

尚未闭环的发布事项统一维护在 [`docs/deployment/release-checklist.md`](./docs/plans/release-checklist.md)，功能级待验证项维护在 [`docs/developer/projects/pending-verification.md`](./docs/plans/pending-verification.md)。不要在开源仓库提交个人服务器信息、临时桶名、本机路径或单次调试/验收过程日志。部署文档维护在 [`docs/deployment/`](./docs/deployment/README.md)，部署形态或执行拓扑变化后在部署文档中更新。模块拆分随相关风险修改推进，不因文件行数开启全仓重构。

出现以下情况时，同步更新顶层 `README.md`：

- 产品定位、核心能力、典型用户流程或最终用户理解路径发生变化。
- 平台模块职责、架构关系、部署入口或文档导航发生变化。

出现以下情况时，同步更新顶层 `AGENTS.md`：

- 开发协作规范、编码约束、测试要求或文档约束发生变化。
- Backend、Editor、Runtime、Renderer 或 AI 工具体系修改策略发生变化。

出现以下情况时，优先更新 `.agents/skills/dev-start-test/`：

- 本地启动、停服、端口、测试选择、E2E 数据重置、全量/专项测试流程或交付前验证发生变化。
- 新增或修改开发测试脚本，或沉淀出可复用的排障经验。
- `AGENTS.md` 不重复维护这些命令细节，只保留触发条件与原则。

出现以下情况时，优先更新 `docs/developer/` 下专题文档：

- 部署、CI/CD、测试设计文档、接口契约或跨模块联调发生变化。
- 接口契约尚未稳定但需要跨模块联调，应先在文档中声明请求路径、入参、出参和错误语义。
- 面向开发者的现行契约、模块说明和操作指南保留在对应模块目录；未实施的规划方案与发布检查清单放入 `docs/plans/`，完成后把稳定结论回填现行文档，不要将过程调试记录或实机回执留在开源仓库。迁移文档时同步修复仓内链接。

出现以下情况时，优先更新 `docs/user/` 下用户文档：

- 用户理解路径、平台使用流程、AI 协作方式、项目状态路线或面向使用者的功能说明发生变化。
- 新增或替换文档配图、截图和占位图时，图片资源应统一放在 `docs/assets/`。

出现以下情况时，优先更新 `docs/developer/runtime/` 下 Runtime 相关开发文档：

- Runtime 新增开发命令、目录结构、插件系统、构建机制、页面体系或 Runtime Kit 能力。
- Runtime 内部编码规范、页面开发方式或运行时配置发生变化。

## 6. 命名约定

- `web-presentation`：当前平台主仓库。
- `runtime/`：平台页面与演示运行时服务源码目录（基于 Vue 3 + Vite）。
- `Runtime`：平台架构中的预览、渲染与构建执行角色。
- `packages/render-contracts`：远程渲染纯契约包。
- `renderer/`：独立远程渲染执行服务。
- `Renderer`：执行截图与渲染诊断的单槽 Chromium 服务。
- `Editor`：面向用户的创作工作台。
- `Backend`：平台控制面服务。
