# 测试命令与验证矩阵

本文件是 `dev-start-test` 技能的测试执行参考，承接原 `AGENTS.md` 测试章节的命令、入口语义、按改动补测映射和交付前验证。`AGENTS.md` 只保留“按本技能选择最小充分测试集并汇报”的总体要求。

## 1. 常用命令与语义

### Backend

```bash
pnpm run test:backend          # 全部 marker
pnpm run test:backend:unit
pnpm run test:backend:api
pnpm run test:backend:integration
pnpm run test:backend:pg-claim
pnpm run test:backend:runtime-state-parity
```

- Backend 测试默认 `REDIS_URL=memory://test`，不依赖 Redis。
- 分组入口沿用 marker 筛选，保留 `contracts/` 中显式标记的 unit 用例，不用目录过滤缩小门禁。默认报告最慢 15 项；定向排障可执行 `uv run --project backend pytest -c backend/pyproject.toml <测试文件> -k <名称>`，失败重跑可追加 `--lf`，提交前仍按改动范围补足门禁。
- 迁移行为测试通过进程内 Alembic API 执行真实 `env.py`、DDL 与事务，仅复用 Python 导入缓存，每个用例仍独立建库。空库到 head 的 CLI、`os._exit` 崩溃回滚与真实 PG 对拍保留；不得用 stamp 或共享可写数据库替代。
- `test:backend:pg-claim` 执行 PostgreSQL 认领形态与双库迁移对拍；提供 `P4_POSTGRES_DATABASE_URL` 时跑真实 PG，CI 以 `P4_POSTGRES_REQUIRED=1` 强制缺配置失败。
- `test:backend:runtime-state-parity` 校验 Runtime 状态适配契约。发布验收时将 `RUNTIME_STATE_PARITY_REDIS_URL` 指向专属 Redis 实例的非 0、非 15 库，确认真实 Redis 用例没有跳过。
- `pnpm run test:lite:runtime-state-drill --mode <模式> --image <Lite 镜像 ID>` 依次运行 `restart-drill`、`redis-drill` 和 `baseline`（不在 `test:all` 内）。使用空闲回环端口，报告在 `test-results/lite-runtime-state/`。按项目预览续签核对重启后旧数据 410、新数据 200，断连时创建和续签均应为 503，恢复后可再次创建并续签。预览宿主页本身的 200 不能证明数据仍可用。

### Editor

```bash
pnpm run test:editor
pnpm run test:editor:check
pnpm run test:editor:build
pnpm run test:editor:gate      # check + test + build
```

### Runtime

```bash
pnpm run test:runtime
pnpm run test:runtime:gate     # check + test + build
```

无浏览器单测可仅为当前测试进程设置 `RUNTIME_ROLE=preview`，保留 Vue 插件并避免 Vite 启动构建队列领取循环；例如 PowerShell 在调用前执行 `$env:RUNTIME_ROLE='preview'`，勿写入 `.env`。不要以 `check` 角色替代：该角色会裁掉 Vue SFC 插件，导致 `.vue` 测试在 import analysis 阶段失败。测试文件内部仍可显式验证全部角色。

### 根仓契约、仓库与 workspace

```bash
pnpm run test:contracts                  # 根仓跨模块契约，不等于 backend/tests/contracts
pnpm run test:repository                 # 文档链接、部署边界、环境覆盖
pnpm run test:python-workspace           # 全成员共装环境、包解析与根目录 CLI
pnpm run test:contracts:docker-context   # 合成配置验证 Docker 排除规则
pnpm run test:contracts:compose-images   # compose 镜像契约
pnpm run test:contracts:gateway          # 真实 Nginx 网关契约回归
pnpm run test:contracts:cli-skill        # CLI Skill 示例契约
pnpm run test:contracts:generated        # codegen 漂移检查
```

- HTTP DTO 修改后先运行 `pnpm run codegen:editor-api`，必要时运行 `codegen:preview-types` / `codegen:model-view-types`，再运行 `test:contracts:generated`。
- `test:repository` 检查文档链接、部署边界和环境覆盖，并运行 `dev-*.test.ts` 中的停服规划、命令入口、E2E 预检与地址隔离测试；改 AGENTS/技能后优先运行。
- 飞牛 FPK 打包模板、安装与升级脚本、发布附件重试逻辑由 `test:repository` 中的 `fnos.test.ts` 在临时目录验证。打包用例用真实脚本生成桌面路径和 Socket 挂载，只替代 `fnpack` 归档。改动入口后按[桌面入口验证说明](../../../../deploy/fnos/README.md#验证桌面入口)复核实际 FPK 和跳转。Windows 使用 Git Bash。附件用例需要 `jq`，本地缺少时会跳过该组，CI 必须执行。测试不操作真实 NAS 或 GitHub Release。

### Renderer 与渲染契约

```bash
pnpm run test:render-contracts
pnpm run test:renderer
pnpm run test:render-e2e
```

- `test:render-contracts` 运行 `packages/render-contracts` 契约单测；`test:renderer` 运行 Renderer 单测。
- `test:render-e2e` 先准备 E2E 环境，再运行基础页面真实截图 smoke，覆盖 Backend→Renderer→Runtime 和 PNG 下载；三维模型像素截图在 `runtime-heavy` project。必须安装 Node/Python 两套 Playwright Chromium。

### E2E

```bash
pnpm run test:e2e:prepare
pnpm run test:e2e:run      # auth + smoke，不重置数据
pnpm run test:e2e          # prepare + auth + smoke
pnpm run test:e2e:regression
pnpm run test:e2e:all
pnpm run test:seed:smoke
pnpm run test:reset:data
```

- `test:e2e:run` 只执行 Playwright，假设 prepare 已完成；globalSetup 仍校验 Backend 与 smoke 数据指纹。
- `test:e2e` 会重置并播种 smoke 数据、确认服务，再执行 Playwright。
- 默认 project：auth + smoke；扩展回归：visual-edit + ai + runtime-heavy；全部 project：`test:e2e:all`。
- 三维模型真实像素截图在 `runtime-heavy/model3d-screenshot.spec.ts`；已准备好 E2E 环境时，可用 `pnpm exec playwright test --config tests/config/playwright.config.ts --project=runtime-heavy model3d-screenshot.spec.ts` 定向验证。
- E2E 服务拓扑包含 Backend、Editor、Runtime、Renderer；报告与失败产物写入 `test-results/e2e/`。
- E2E 使用独立数据库（库名含 `_e2e`）、Redis DB 15 和 `AI_TEST_MODE=mock`；`prepare` 会重置并播种 E2E 数据。
- `ai` project 用例走 `tests/e2e/fixtures/agent-workspace.ts` 的专属工作空间夹具：内容助手是工作空间级智能体，与 Smoke Workspace 共用会把会话、模型绑定和在途 Run 串台到其它 project 的被测页面；夹具的专属项目名沿用 mock 场景锚定的 `Smoke Project`（`list_entities` 只在本会话工作空间内检索）。
- 工作空间首页统一由 `gotoWorkspaceHome()` 按名称显式解析 ID 进入：Editor 的 `/` 取「最后打开」的工作空间，而 PostgreSQL 下 `last_opened_at DESC` 会把新建空间的空值排在最前，任何用例新建空间都不能依赖 `/` 落回 Smoke Workspace。
- 每次重新 prepare 前必须先停 Backend，再让 prepare 启动；复用运行中的 Backend 可能因数据重置停止后台执行器。`prepare-e2e.mjs --stop-services` 已内置该顺序，并在副作用前拒绝禁用自启、非 mock 或 `TESTING_REUSE_BACKEND=true` 等冲突配置。
- 准备完成后运行 `test:e2e:run`；五个正式 project 用 `pnpm exec playwright test --config tests/config/playwright.config.ts --project=auth --project=smoke --project=visual-edit --project=ai --project=runtime-heavy`，定向重跑追加或替换 `--project=...`。不要省略 project 参数：不带 project 的配置默认收集会把 `acceptance` 也算进来，而它只应在显式指定并带 C3 开关时运行。这些命令不重置数据。`test:e2e:all` / `test:e2e:regression` 会再次 prepare，不用于直接复用已启动的环境。
- `TESTING_REUSE_BACKEND=true` 不应与数据重置混用；只执行 Playwright 时不需要设置该变量，globalSetup 会校验指纹。
- 首次运行安装 Node 与 Renderer 两套 Chromium。

## 2. `test:all` 阶段与未覆盖门禁

`pnpm run test:all` 是主全量门禁，固定执行：

```text
Python 通道：test:backend → test:render-contracts → test:renderer → test:python-workspace
前端通道：  test:editor:gate → test:runtime:gate → test:contracts
两通道全部成功 → test:e2e:all（独立运行）
```

行为：

- 未配置时注入 `TESTING_START_*` 与 `AI_TEST_MODE=mock`，不需要手工设置；技能包装器会提前拒绝继承的冲突值。
- 启动前要求服务端口空闲；`assert-ports-free.mjs` 只检查 127.0.0.1，技能包装脚本会额外检查 `::1`。
- 先执行一次 `uv sync --all-packages --all-groups --all-extras --locked`；后续子进程固定 `UV_NO_SYNC=true`，避免并发裁剪共享 `.venv`。
- 至少 4 个逻辑 CPU 时默认两个通道，否则串行；`TEST_ALL_CONCURRENCY=1` 可强制串行。Vitest 默认最多 `min(4, CPU数-1)` 个 worker，最少 1 个，可用正整数 `VITEST_MAX_WORKERS` 覆盖。Playwright 仍默认 2 workers。
- 任一阶段失败停止派发新阶段，等待已启动阶段结束；E2E 只有在全部前置门禁成功后才运行。首个失败退出码透传，未启动项明确记录。
- 独立阶段日志和耗时汇总写入 `test-results/full/*.log`、`test-results/full/results.json`；并发时控制台只报告阶段开始/结束，失败输出日志末尾。
- 最后的 E2E 阶段会重置并播种 `_e2e` 数据，结束后保留 E2E 服务。
- 不包含下列专项门禁，按改动补跑：

| 改动范围 | 补跑命令 |
|---|---|
| 文档链接、部署边界、环境覆盖 | `test:repository` |
| Docker 构建上下文 | `test:contracts:docker-context` |
| compose 镜像契约 | `test:contracts:compose-images` |
| Gateway / External API 契约 | `test:contracts:gateway` |
| CLI Skill 示例契约 | `test:contracts:cli-skill` |
| codegen 漂移 | `test:contracts:generated` |
| PostgreSQL 认领与双库迁移 | `test:backend:pg-claim` |
| Runtime 状态适配 | `test:backend:runtime-state-parity` |
| lite 运行态演练 | `test:lite:runtime-state-drill` |
| 真实截图链路 | `test:render-e2e` |
| 本地多副本架构演练 | `scripts/testing/docker-architecture.py` |
| 上一正式版镜像升级与旧产物回读 | `scripts/testing/docker_architecture_release_upgrade.py`、`scripts/testing/docker_architecture_release_artifact.py` |

推荐用 `full-test.mjs` 执行全量：它先做依赖与 IPv4/IPv6 端口预检、可选停服/装浏览器，再调用 `pnpm run test:all`。

## 3. 按改动补测映射

- **AI 工具规格、披露组或前端工具说明**：补充防漂移测试，确保工具 key、运行时 Tool、披露工具组和 `agent_guide` 一致。
- **Runtime Kit manifest 或公开 import path**：补充 Backend 契约测试和 Runtime manifest 测试。Scene 是唯一页内编排入口，旧时间轴链路已随 C2 清零；全量与 C3 必需实机验收在合并 main 前收口，不以未完成正式验收阻止开发调试。
- **预览、截图、构建、资源引用或 Runtime 回源**：补充相关 integration、contract 或 E2E smoke；三维模型渲染改动另补 `runtime-heavy/model3d-screenshot.spec.ts`。
- **Kit 导入门禁/清单身份**：补跑 Runtime 的 `runtime-kit-preview.integration.test.ts`、`runtime-kit-worker.integration.test.ts`、`runtime-build-id.test.ts` 和 Backend 的 `test_runtime_module_policy.py`、`test_runtime_kit_identity.py`；前两项通过真实 Vite resolver/子进程验证，不需要业务服务或数据库。继续使用 `RUNTIME_ROLE=preview`，不以纯门禁函数测试替代真实 alias/IPC 接线验证。
- **认证、权限、工作空间隔离**：补充多用户访问或 API 权限测试。
- **HTTP DTO / OpenAPI**：运行 codegen 后执行 `test:contracts:generated`，并联动 Editor/Runtime/契约测试。
- **DB 方言、写冲突、后台任务认领**：补充 `test:backend:unit`、`test:backend:integration` 与 `test:backend:pg-claim`。
- **Renderer / 渲染契约**：运行 `test:render-contracts`、`test:renderer`；涉及真实渲染链时补 `test:render-e2e`。
- **文档、部署、仓库边界**：运行 `test:repository`；涉及 Docker/compose 时补对应契约测试。
- **CLI/Gateway 契约**：运行 `test:contracts:gateway` 与 `test:contracts:cli-skill`。
- **跨多端或发布前**：运行 `pnpm run test:all`，再按上表补未覆盖门禁。
- **Motion 收敛规划的开发与实机分工**：按[当前工作包清单](../../../../docs/archive/developer-work-2026-12/playback-redesign/work-packages/README.md)执行。A1/A2 只核对现状与准备契约、验收设计；B0–C2 已逐包运行单测、无浏览器集成、类型/构建、契约与生成门禁，并保持默认截图和导出的接线与开发回归；真实浏览器、远程 Renderer、生产镜像、独立产物、多窗口、发声、WebGL 与长稳统一由 C3 验收。驱动旧时间轴的 `tests/experiments/motion-g1/`、`motion-regression/` 与 `motion-g2/` 夹具已随旧链路删除；保留的五个选型实验（`motion-authoring`、`motion-wp01`、`motion-story`、`motion-luna`、`motion-final`）不引用平台源码，只作历史决策证据，不再执行。未运行项明确记录，开发替身和历史证据不得记为新实现实机通过。
- **WP01 动画技术原型**：按 [实验说明](../../../../tests/experiments/motion-wp01/README.md)准备隔离比较依赖，再运行 `node tests/experiments/motion-wp01/run.mjs`；使用独立浏览器、回环随机端口和生成素材，不 prepare E2E、不重置开发库。它不替代产品 Runtime/Renderer 门禁。
- **Scene 跨端 E2E**：准备独立 `_e2e` 服务后直接运行 `pnpm exec playwright test --config tests/config/playwright.config.ts --project=smoke tests/e2e/specs/smoke/scene-*.spec.ts tests/e2e/specs/smoke/protected-media.spec.ts`，验证 Editor 预览播放/停止、正式放映三种推进与保持/释放、受保护媒体 HEAD/Range、双窗口 v5 协议、默认远程截图和导出隔离；复用已启动环境时不重复 prepare。新增相关交互后运行 `--project=auth --project=smoke` 检查并行回归。三维动作、旁白与 cue 的联合闭环在 `--project=runtime-heavy scene-joint.spec.ts`，需显式设置 `SCENE_JOINT_ACCEPTANCE_ENABLED=true` 并在有头实例运行。已移除的指定状态截图字段只验证明确拒绝，不把默认截图当作指定状态通过。
- **Scene 内容校验**：初始化、静态声明或准备逻辑变化时，运行 Runtime 的 `useStaticPresentation.v1.test.ts`、`render-ready.test.ts`、`src/core/scene`，Renderer 的 `test_content_error_diagnostics.py`、`test_static_presentation.py` 与 Backend 的 `test_code_check.py`、缓存/指纹测试。涉及链路变化时，用已授权工作空间内现有页面的只读候选校验确认错误候选拒绝、合法候选通过，核对错误码与字段定位；不以编译成功、静态截图或本项回归代替动态验收，不重置开发数据。
- **C3 集中实机验收入口**：`acceptance` project 不在 `test:e2e:all` 与 `test:all` 内，只在显式 `--project=acceptance` 时运行，且必须先准备 `_e2e` 环境。长稳 `pnpm run test:c3:soak`（有头、单 worker、默认 30 分钟；`C3_SKIP_SOAK=1` 跳过，少于 30 分钟需 `C3_SOAK_ALLOW_SHORT=1` 且只作自检）；A04 曲线与 WebGL 恢复 `pnpm run test:c3:a04`（`C3_A04_CYCLES` 仅供自检下调）；多屏授权 `pnpm run test:c3:multiscreen`（必须有头，无头一律 `NotAllowedError`）；受保护媒体慢速用 `protected-media-slow.spec.ts`。证据写入测试附件与 `.tmp/c3-evidence/`，不把自检缩短版当成验收结论。
- **编排与 Vue SFC 创作选型**：按[功能夹具说明](../../../../tests/experiments/motion-authoring/README.md)准备固定候选版本，运行 `node tests/experiments/motion-authoring/run.mjs`；仅类型与功能核对，不采集性能，不运行上面的历史性能实验，也不重置业务数据。
- **真实资源完整 SFC 创作对照**：按[完整故事夹具](../../../../tests/experiments/motion-story/README.md)运行 `prepare-assets.mjs`、`run.mjs`、`probe-events.mjs`；GSAP/Anime.js 的三路线六组合覆盖真实旁白、裁切视频、骨骼、静态状态和嵌套静默回调。素材可单独重建，不必运行历史性能实验；不启动业务服务或重置业务数据，不替代 Runtime/Renderer 产品验收。
- **Luna 独立创作小样**：按[评测夹具](../../../../tests/experiments/motion-luna/README.md)使用 `evaluate.mjs` 对指定候选和未占用阶段名做独立类型/浏览器检查，不覆盖本地归档；历史逐阶段源码与评分只保留在本地证据目录，不随仓库提交。首轮真实失败和评测器注入的预期失败必须分开汇报，不算作生产回归。不启动业务服务、不运行性能基准，不替代正式 G2 模型创作验收。
- **GSAP/G0 最终收口**：按[固定适配模板夹具](../../../../tests/experiments/motion-final/README.md)运行 `evaluate.mjs` 与 `production.mjs`；八个新 Luna 上下文的生成/修改/复用/修复首次提交及静态构建均8/8通过。裁剪验证使用 `prepare-production.mjs`、真实 `pnpm --prod` 和 `production.mjs`，Vite/插件/TypeScript保留为执行依赖、vue-tsc裁掉。研究包误裁TypeScript的失败只保留在本地归档，不能覆盖原始评分；不启动产品服务，不替代完整镜像/G1/G2或性能门禁。

## 4. 专项环境与交付前验证

### 本地多副本架构演练

若 `seed` 在 `/api/ai/chat-provider-configs` 返回 422，先核对目录供应商和模型能力字段。演练使用支持 Chat Completions 的目录协议，必须固定指向容器内的 `http://mock:8090/v1`，不要使用真实供应商地址或密钥。

使用 `scripts/testing/docker-architecture.py`，必须创建专属数据库、Redis、卷和回环端口，不能复用开发数据。阶段操作按依赖串行执行，结束后仅清理本项目；命令与证据边界见 [本地 Docker 架构演练](../../../../docs/developer/testing/docker-architecture-drill.md)。

上一正式版升级先在同一专属项目完成旧版 `seed`、`browser-same`、`pipeline` 和 `browser-build`，记录镜像 digest 与旧 ZIP 摘要，再用 `docker_architecture_release_upgrade.py` 排空业务容器、运行候选迁移并核对实际镜像；`docker_architecture_release_artifact.py` 经候选 Backend 重读原 ZIP 并在浏览器加载。若迁移已完成但本机就绪探针超时，只能在核对 revision 和实际容器后使用 `--resume` 续验，不能重跑升级或重置数据库。并行启动多套完整演练会占用较多 Docker Desktop 资源，按项目串行验收并分别 `cleanup`。

### E2E 环境

- 端口：8000/5173/7373/7400 必须空闲；同时检查 IPv4 与 IPv6。
- 依赖：默认本机 `_e2e` 数据库与 Redis DB 15；可用 `E2E_DATABASE_URL`/`E2E_REDIS_URL` 覆盖。
- 首次运行安装两套 Playwright Chromium；E2E 报告与失败产物在 `test-results/e2e/`。
- 预览域断言不得依赖系统 DNS：`preview.localhost` 只在浏览器内按 `*.localhost` 约定解析到回环地址，Playwright `ApiRequestContext` 会 `getaddrinfo ENOTFOUND`。需要产物响应头时在预览页内同源 `fetch`；prepare 预检会提示 hosts 修复方式。
- 结束或切换到开发环境前，先停止 E2E 服务，再按开发流程启动。

### 交付前验证

- E2E 必须覆盖远程截图实际产物，不以按钮可见或占位断言代替。
- 交付 Dockerfile 必须纳入镜像构建、实际启动与发布矩阵。
- 修改 Gateway 或 External API 契约时，运行真实 Nginx 回归 `pnpm run test:contracts:gateway`（或 `python scripts/contracts/test-gateway-openapi.py`）；发布后从外部 Gateway 使用 `scripts/contracts/check-gateway-openapi.py` 验证契约 JSON，不能以 HTTP 200 或 Backend 直连替代。
- CLI 请求契约失败直接报错，不引入离线契约或缓存降级。

## 5. 汇报与产物

- 最终说明必须写清楚：实际运行的命令、通过/失败数量、失败摘要、未运行项及原因。
- 全量测试失败时报告失败阶段与退出码，区分已启动并完成的阶段与未运行项；不要跳过失败阶段直接重跑全量。
- 服务日志：开发服务在 `.tmp/dev-logs/`；E2E 服务在 `test-results/e2e/services/`。
- E2E 报告与失败产物：`test-results/e2e/html-report/`、`test-results/e2e/artifacts/`。

## 6. 相关文档

- [平台测试治理说明](../../../../docs/developer/testing/strategy.md)
- [E2E 冒烟套件重设计](../../../../docs/archive/developer-work-2026-10/e2e-redesign.md)
- [本地 Docker 架构演练](../../../../docs/developer/testing/docker-architecture-drill.md)
