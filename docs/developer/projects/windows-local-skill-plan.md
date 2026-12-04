# Windows 本机服务 Skill 架构与分阶段实施计划

规划日期为 2026-11-25，状态为待实施。建议设立独立的本机发行仓 `web-presentation-local`（暂定名，尚未建仓）。主仓评估基线为 `dev@20220af98339`，CLI 仓为 `master@48cabf517b17`。CLI 工作树含未提交的 Skill 编辑，发行清单只接受固定的上游版本。

## 1. 用户拿到什么

用户取得一个 Windows x64 离线 ZIP，将其中的 `web-presentation/` 放入支持本机命令执行的 Agent 的 Skill 目录，即可要求 Agent 创建演示、修改页面、取预览和截图。首次使用自动初始化本机工作区，以后复用。人可以在系统浏览器里打开现有 Editor，继续手动编辑、放映和导出。

首版按 Windows 11 x64、当前 Windows 用户、单实例和普通用户权限估算。目标机器已有可用的稳定版 Edge 或 Chrome。包内提供 CLI、Python、Node 和应用依赖，安装与本地编辑、构建、截图均可在断开公网时验收，用户无需预装 Docker 或开发工具。外层 Agent 是否能离线推理取决于它使用的模型。使用外层 Agent 通过 CLI 创作时，无需再配置平台内置 AI。平台内云模型和远程素材按其实际网络依赖工作。

同时保留现有连接远程 Backend 的轻量 Skill 和 PyPI 安装流程。原生桌面窗口、Windows 系统级服务、自动联网更新、云同步、内置大模型和 MCP 均留在首版范围之外。

## 2. 如何运行

```text
Agent → Skill 内 wp.ps1 → 包内 wp → 本机网关 /api/v1 → Backend → SQLite、资产目录
             │                  （已选远程 Profile 时连接原 Backend）
             └→ 本机启动器 → 管理网关、Backend、Runtime、Renderer 的生命周期

系统浏览器 → 网关业务入口 → Editor 静态文件、业务 API、可信预览宿主
          → 独立预览主机名 → Runtime（Node / Vite 编译、预览与构建）
Backend → render_requests → 单槽 Renderer → 无界面 Edge / Chrome → Runtime 页面
```

| 部件 | 实施决定与现有依据 |
| --- | --- |
| 启动器 | 以当前用户运行，后台生命周期独立于一次 CLI 调用和一次对话。相同用户的两个 Agent 并发启动时共享一个实例。启动器持有实例锁、进程树和服务就绪状态，正常退出先排空任务，异常退出后回收自有进程。Windows Job Object 的子进程归属及真实 Agent 退出行为由 P0 验证。现有 Linux 编排提供迁移、凭据和探活顺序。[Lite 启动入口](../../../deploy/docker/entrypoints/start_lite.sh) |
| 网关与 Editor | 建议复用包内 Node 托管 Editor 和反向代理，仅在回环地址监听。业务主机名与预览主机名分开，业务 Cookie 保持 host-only。启动器优先复用已分配端口，并把实际地址写入本机描述文件、传给各服务。对齐现行路由、Host/Origin 校验、SSE、WebSocket、私有文件 Range 和构建产物访问。探活及内部回源使用明确的回环地址，普通用户安装无需改 hosts。[网关路由](../../../deploy/docker/nginx/web-presentation.conf) · [预览源站契约](../runtime-integration/preview/README.md) |
| Backend 与存储 | 单 Backend 进程，使用 SQLite、`memory://lite` 和本地文件驱动。业务对象、任务和资源继续由 Backend 管理。持久化队列按现有租约与围栏恢复，普通 AI Run 中断沿用现行语义。[Lite 部署](../../../deploy/compose/compose.sqlite-lite.yml) · [任务运行时契约](../architecture/task-runtime-contract.md) |
| Runtime | 随包交付原生 Windows Node、Runtime 源码、生产依赖、Runtime Kit 清单和 `.runtime-build-id`。动态 Vue 编译、诊断子进程和构建都需要可执行的 Node。临时工作区和 Vite 缓存放在用户可写目录。生产包须脱离源码仓、pnpm store 和开发依赖实际运行。[Lite 构建配方](../../../deploy/docker/Dockerfile.lite) · [Runtime 构建 Worker](../../../runtime/src/core/plugins/runtime-build-worker.ts) |
| Renderer | 独立进程携带 Python Playwright 及其驱动。自检优先实际启动 `msedge`，失败再试已安装的 `chrome`，正式任务使用自检选中的通道，每个 attempt 新建浏览器与 Context。两者均不可用时返回现有浏览器不可用原因，截图请求和依赖渲染诊断的写操作返回可定位的失败原因。保留服务凭据、预览票据、期限及取消语义。[启动自检](../../../renderer/wp_renderer/startup_check.py) · [执行器](../../../renderer/wp_renderer/engine/executor.py) · [渲染契约](../backend/remote-render-service.md) |

**浏览器版本属于渲染输入。** 启动器把实际通道、浏览器完整版本和现有渲染配置合成同一个 profile 摘要，传给 Backend 与 Renderer，并复用已有截图、诊断指纹。服务运行期间若系统浏览器升级，先识别新版本，再由启动器协调刷新两端，旧 attempt 不得以新身份提交。2026-11-25 已用 Python Playwright 1.63.0 在本机 Edge、Chrome 分别生成 800 × 450 PNG，仓内布局脚本均检出预置的右侧 80 px 溢出。这项证据覆盖浏览器通道和布局脚本。随包启动、真实票据、三维与媒体的完整链路在 P3/P5 验收。[检查指纹](../../../backend/app/services/code_check_fingerprint.py) · [截图身份](../../../backend/app/services/page_screenshot_fingerprint_service.py)

## 3. 三仓职责与发行流程

**建议从 P0 起单独维护 Windows 本机发行。** 启动器、离线安装和数据升级有自己的修复节奏。例如 Windows 上遇到端口冲突或启动器残留，可以固定平台与 CLI 版本，修复启动器后单独发布 ZIP。拆仓的代价是维护一份上游版本锁和一条 Windows 流水线。主仓仍维护平台业务与服务协议，CLI 仓仍是创作 Skill 的唯一内容源。

| 责任仓 | 维护和修改的内容 | 交付与调用边界 |
| --- | --- | --- |
| 主仓 `web-presentation` | Backend 的首启身份与可配置数据目录，Runtime 对可写缓存和发行身份的支持，Renderer 的通道、自检与指纹。按改动验证原有网页、容器和 External API 路径。 | 提供确定提交的源码、根锁文件、现有构建入口及测试记录。发行仓依这些输入构建同版 Backend、Editor、Runtime、Renderer，复用主仓的迁移和 Runtime Kit 清单。[Lite 构建配方](../../../deploy/docker/Dockerfile.lite) |
| CLI 仓 `web-presentation-cli` | 维护 `wp`、API Client、Profile、创作指引及轻量 wheel。补充包内调用需要的显式 Profile/凭据来源，Skill 按发行变体选择入口，安装器能识别另一变体及用户修改。 | 提供有版本和内容清单的 wheel，内含 API Client、`SKILL.md` 和 `references/`。内容操作继续走 External API。CLI 仓独立发布 PyPI 包。[CLI 集成分工](../cli.md) · [CLI 分发说明](https://github.com/LLMxPM/web-presentation-cli/blob/master/docs/public-distribution.md) |
| 拟建发行仓 `web-presentation-local` | Windows 用户态启动器、回环网关、`scripts/wp.ps1`、系统凭据交接、备份/回滚、离线组包、干净机验收及发布。发现业务或 CLI 缺陷时回上游修复，再更新锁定版本。 | 独立产出本机 Skill ZIP、摘要、实测版本组合、安装恢复说明及对应的 Windows 验收记录。直接消费上游代码与 wheel，避免复制平台业务逻辑和创作知识库。 |

**从上游输入到 ZIP。** 发行仓锁定平台完整提交、CLI wheel 版本及 SHA-256、Skill 兼容范围和随包解释器版本。依主仓 `uv.lock` 和 `pnpm-lock.yaml` 构建 Windows 载荷，随附迁移、配置模板、原生扩展及离线缓存。Backend 与 Renderer 保持 Python 依赖隔离。组包时从锁定的 wheel 安装 CLI 和 API Client，提取同版官方 Skill，再加入 Windows 入口、运行载荷及变体清单。轻量与离线变体同名，安装器应识别目标变体和用户修改。

**一次构建，一份发布证据。** 发行仓提交版本锁变更时验证对应组合。候选 ZIP 通过干净机和宿主验收后，按同一 SHA-256 发布。重新打包产生新摘要时重新验收。上游日常提交由各自的工程门禁决定是否合入。

**文件布局（拟定）。** ZIP 解压后以 `web-presentation/SKILL.md` 为入口，同目录包含 `references/`、`scripts/wp.ps1`、发行清单和 Windows 载荷。入口脚本只依赖 Windows 随附的 PowerShell 与 .NET，从脚本所在目录读取清单并验证载荷，再调用包内程序。调用全程保留工作目录、参数、退出码和 JSON 输出。首次运行把载荷展开到 `%LOCALAPPDATA%\WebPresentation\versions\<release>\`，待迁移与就绪检查成功后原子切换生效版本。SQLite、文件资产与持久化密钥归入独立的 `data\`，实例状态、缓存、日志和升级备份也各有目录。删除或更换 Skill 后可从相同用户的数据目录重新打开项目。

**版本对接。** 发行清单至少记录平台/架构、发行仓提交、主仓提交与发布号（如有）、CLI wheel 版本与摘要、Skill 版本与兼容范围、启动器协议、Runtime build ID 及载荷 SHA-256。组装时校验上游来源与锁定身份，首启检查协议、平台和解包结果。完整性或兼容性检查失败须在打开现有数据库前退出。最终 ZIP 的校验信息随发版渠道提供。P0 确定签名方案，并实测压缩包大小、解包所需磁盘空间与冷启动耗时。

## 4. 首启、命令与升级契约

以下为候选接口。P0 冻结启动器命令、状态字段和本机凭据交接约定。发行仓入口处理本机生命周期，内容调用转交包内 CLI。现有内容命令继续使用 `/api/v1` 的工作空间鉴权、Scope、幂等键、版本与 Job 终态。[External API v1](../reference/external-agent-api.md)

| 操作 | 用户或 Agent 的可观察结果 |
| --- | --- |
| 首次内容调用 / `wp.ps1 local start` | 在单实例锁内校验并展开版本、迁移数据库、初始化身份、启动服务并等候就绪。并发或重复执行返回同一实例和工作空间。端口被他人占用时换用空闲端口并更新本机描述信息。 |
| `wp.ps1 local status` / `local doctor` | 查询无需启动服务。JSON 返回版本、状态、业务地址、各服务就绪状况和 Renderer 通道/版本。失败以非零退出码和稳定原因区分包损坏、版本不匹配、迁移失败与浏览器不可用。普通状态输出与日志均脱敏。 |
| 内容命令 / `local open` | 离线包默认显式选择独立本机 Profile。用户显式指定远程 Profile 时直接走原路径。支持从任意工作目录创建页面、轮询 Job、下载 PNG。`open` 用系统浏览器打开本机 Editor。用户已有的当前 Profile、目标工作空间和远程凭据不因本机首启被改写。 |
| `wp.ps1 local stop` / 替换发行包 | 停止接收新任务并在有界时间内排空，回收本实例拥有的进程。升级在停写后取得数据库、素材和密钥的一致备份，再用候选版本迁移及探活。迁移或就绪失败时恢复匹配的旧程序与旧数据快照，报告日志和备份位置。普通停服和移除 Skill 均保留数据。 |

### 4.1 本机身份与鉴权适配

**适配集中在首启建户、授权与凭据交接。** Windows 用户身份用来确定谁可以管理本机实例和读取其凭据。Backend 继续用平台用户、工作空间成员和各入口的凭据决定请求能做什么。发行仓选定独立的本机启动模式，不能仅凭 SQLite 或回环地址推断该模式，否则会改变已有 Lite 部署的登录语义。

| 调用方 | 本机版需要适配 | 每次请求沿用的主仓判定 |
| --- | --- | --- |
| 启动器 | 在实例锁内由 Backend 执行一次性本机初始化，建立普通创作用户（`workspace_user`）、默认工作空间及 owner 成员关系。初始化使用受当前 Windows 用户控制的进程入口，业务网关不发布建户或领密钥接口。默认管理员首启逻辑只用于原有部署模式。 | 网关仅监听回环，受保护的 HTTP 接口照常验凭据。Windows 账户归属用于本机管理，来源 IP、端口与自报用户名均不能授予业务身份。[Backend 启动顺序](../../../backend/app/main.py) · [默认管理员初始化](../../../backend/app/services/bootstrap_service.py) · [工作空间创建](../../../backend/app/services/workspace_service.py) |
| Agent / 包内 CLI | 首次创作自动获得绑定默认空间的个人访问令牌（PAT）。按首版支持的创作、预览、截图等操作从现有 operation 注册表确定 Scope，`all_workspaces=false`。发行仓保管本机凭据，CLI 从受保护的本机来源装配独立 Profile，核对实例与 endpoint 后才发送。显式远程 Profile 走原有凭据路径。 | `/api/v1` 继续验证 Bearer PAT、有效期、吊销、用户状态、操作 Scope、工作空间授权和实时成员资格。正文与配置变更使用原有权限和幂等规则。[PAT 服务](../../../backend/app/services/api_access_token_service.py) · [External 鉴权依赖](../../../backend/app/api/dependencies_external.py) |
| 人 / 系统浏览器中的 Editor | 首版建议首次人工打开时由该 Windows 用户在本机交互入口设置创作账户口令，随后使用原登录页。有效会话可直接复用。Agent 首次创作无需等待人打开浏览器。 | 现有登录接口核验口令、创建可注销会话，业务主机写入 host-only、HttpOnly Cookie。业务写入校验受信 Origin，预览主机名独立于业务主机名。仅更换端口不能隔离 Cookie。[登录接口](../../../backend/app/api/routes/auth.py) · [Cookie 写入](../../../backend/app/api/auth_cookie.py) · [业务来源校验](../../../backend/app/api/business_origin.py) |
| Runtime / Renderer | 发行仓在本机生成、按角色交付内部凭据并配置实际回环地址。系统 Edge/Chrome 使用独立捕获上下文。 | 预览浏览器和 Renderer 浏览器使用限定 artifact 的短期票据 P，Runtime/构建 Worker 回源使用服务票据 S，Backend 调用 Renderer 控制 API 使用独立的 Worker 服务凭据。预览页只取得本次预览授权。[票据分工](../runtime-integration/preview/README.md) · [Renderer 控制鉴权](../../../renderer/wp_renderer/security/auth.py) |

**凭据生命周期。** 按 Windows 用户和实例持久化身份映射、授权状态与令牌公开 ID，重复或并发首启复用同一身份。首次交接中断时，只对已确认仍在初始化的授权恢复交付或作废未交付令牌，再完成初始化。已完成授权后的丢失、过期、吊销或账号禁用应按原语义报错，普通启动不会补发。重新授权通过用户显式操作，并重新核对账号和成员资格。CLI 本机 Profile 仅持有凭据引用。原始 PAT 使用当前用户范围的 DPAPI 与用户目录 ACL 保护，服务密钥只交给其消费进程。日志、状态 JSON、URL 和启动命令行均不携带登录秘密。同机同一用户的受信进程属于这一信任范围。[Windows DPAPI](https://learn.microsoft.com/en-us/windows/win32/api/dpapi/nf-dpapi-cryptprotectdata)

以上工作计入 P2 和候选包的身份验收。若产品另行要求人工首次打开 Editor 也免输口令，再评估一次性本机授权换取普通浏览器会话的交互与失效机制。首版可独立于 CLI OAuth 计划交付。

## 5. 分阶段工作与人日

按一名熟悉平台与 CLI 的工程师估算，单位为人日。每行是增量，同一次联调按承担的仓库分摊，发行仓列包含环境搭建和验收。上游可并行交付，合计人日表示总投入。

| 阶段及前置 | 主仓 | CLI 仓 | 发行仓 | 合计 | 阶段产物与退出条件 |
| --- | ---: | ---: | ---: | ---: | --- |
| P0 三仓接口与样包 | 1 | 0–1 | 3–5 | 4–7 | 上游确认编译、身份和调用入口。发行仓建立版本锁，在普通用户 VM 用样包完成一页编辑、预览、截图和构建。记录体积、冷启动、峰值内存及进程回收，修订估算 |
| P1 可重复构建与启动，依赖 P0 | 1–2 | 0–1 | 4–5 | 5–8 | 主仓补可配置路径，CLI 确认可搬移调用。发行仓实现 Windows 构建、网关、启动器和状态命令。验收中文路径、端口占用、并发启动及关闭对话后复用 |
| P2 首启与创作，依赖 P1 启动契约 | 2–3 | 2–3 | 1–2 | 5–8 | 主仓实现专用初始化并复用业务鉴权，CLI 适配本机凭据来源，发行仓保管并交接凭据。零配置创建两页，重开修改原项目，按 A7 验证身份与撤销 |
| P3 浏览器兼容，可与 P2 并行 | 2–3 | 0 | 2–3 | 4–6 | 主仓实现自检/任务通道选择和指纹。发行仓用包内 CLI 在 Edge/Chrome 跑 A3 并验证资源回收。P0–P3 完成后交付内测包 |
| P4 离线发行与升级，依赖 P1–P3 | 1 | 1–2 | 8–11 | 10–14 | 主仓核对迁移，CLI 验证两种 Skill 变体的识别。发行仓交付版本化 ZIP、备份/恢复和独立验收环境，验证断网首装、损坏包拒绝和迁移失败回滚 |
| P5 候选包发布，依赖 P4 | 1–2 | 1 | 6–10 | 8–13 | 上游按联合验收发现的问题修复各自回归。发行仓从最终 ZIP 完成 A1–A7，包含真实宿主创作和旧数据升级，凭相同摘要发布并归档 |
| **总计** | **8–12** | **4–8** | **24–36** | **36–56** | **原型累计 4–7，内测累计 18–29，首版累计 36–56 人日** |

相对两仓方案的 34–52 人日，增加约 2–4 人日，用于三仓版本锁和独立构建、验收环境的接线。Windows 组包、干净机与升级演练主要是调整归属。若需另行准备 Windows VM 快照或真实 Agent 测试席位，P0 记录准备条件与等待时间。

## 6. 验证分层与发布验收

主仓现有 E2E 在开发服务和隔离的 `_e2e` 数据上验证平台行为，CLI 发布流水线在 Ubuntu 验证客户端、wheel 和内置 Skill。Windows 用户拿到的是 ZIP，还需要观察宿主能否发现 Skill、无开发工具能否首启，以及换包后能否继续编辑原项目。[主仓质量流水线](../../../.github/workflows/reusable-quality.yml) · [主仓测试矩阵](../../../.agents/skills/dev-start-test/references/testing-matrix.md) · [CLI 发布流水线](https://github.com/LLMxPM/web-presentation-cli/blob/master/.github/workflows/publish.yml)

| 触发与责任仓 | 输入和环境 | 验证与放行依据 |
| --- | --- | --- |
| 平台或 CLI PR，各自上游 | 源码及各仓测试依赖 | 主仓按改动测 Backend、Runtime、Renderer、网关和 External API 契约。CLI 仓测命令、Profile、wheel 与内置 Skill，跨仓契约钉住主仓提交。各自决定 PR 是否合入 |
| 启动器、打包逻辑或上游版本锁 PR，发行仓 | Windows 构建机从固定输入产出临时 ZIP | 自动核对摘要、必需文件、入口和轻量包边界。在临时用户数据目录经 `wp.ps1` 启动、创建页面、截图、停止，核对退出码与残留。按失败位置定位到组包或对应上游 |
| 候选版本，发行仓的独立 Windows VM | 从干净 Windows 11 x64 快照还原。普通用户、系统浏览器，产品输入只有最终 ZIP。客体无源码仓、全局 `wp`、Python、Node、Docker 或开发包缓存 | 断公网、保留回环，经包内入口和固定本地素材首装，执行下表可重复的创作、交付和故障用例。验收驱动可放在 VM 外，数据库、端口和服务均由包自行创建。记录实际产物、Job 终态、脱敏日志和 ZIP 摘要 |
| 候选版本，发行仓的真实 Agent 宿主 | 将同一摘要的 ZIP 安装到受测宿主实际发现 Skill 的目录，启动新对话 | 用自然语言创建两页并取指定页截图，关闭对话后重开、修改同一项目。核对宿主实际选择的 Skill、包内入口、页面 ID、版本和 PNG。宿主可联网推理，离线能力由上一项独立取证 |
| 发布升级演练，发行仓 | N−1 正式 ZIP、含旧数据的用户快照及候选 ZIP。首发采用已封存的早期候选作基线，并记录两包摘要 | 从旧包创建数据后按 A5 升级，另从同一快照演练迁移失败恢复。核对恢复后的项目可编辑、密钥可用。按实测摘要发布，未执行的场景标记待验 |

首装从空白用户快照起步，升级从保留旧数据的快照起步，分别使用独立目录。A6 的远程 Profile 对照另开网络可达的测试环境。发布证据关联 ZIP 摘要、上游版本、Windows 与浏览器版本、宿主版本和各用例结果。

| 编号 | 操作 | 通过条件与留存证据 |
| --- | --- | --- |
| A1 首装与创作 | 安装一个 Skill，从中文且含空格路径首次调用。另一个对话同时调用。从 Editor 打开同一项目 | 一个实例、一个默认工作空间。两页及路由可读，页面写入 Job 成功。记录发行摘要、脱敏状态、项目/页面 ID、版本、Job 和 Editor 成功响应 |
| A2 预览与交付 | 断公网，用本地资产编辑、预览、放映，生成静态构建，从现有 Editor 导出 PPTX | 预览资产/字体可读，更新后预览反映新内容。构建 ZIP 可解压并在本机静态服务器打开，PPTX 可打开且页数正确。核对独立预览域、业务 Cookie、私有媒体 Range、事件流与 WebSocket |
| A3 浏览器与诊断 | 分别用系统 Edge 和仅有 Chrome 的环境截图。运行 80 px 溢出对照、中文字体、视频静态帧和三维模型页。模拟通道不可用及版本变更 | CLI 下载的 PNG 可解码、尺寸和代表画面正确，布局报告命中预置溢出。切换版本后重新计算截图/诊断。同一 attempt 的结果、浏览器版本和槽位释放可核对。双通道均不可用时报告原因 |
| A4 生命周期与隔离 | 对话结束后重开。强退子进程、取消渲染、系统休眠恢复。让无关进程占用常用端口 | 已提交数据仍可读，旧 attempt 不提交迟到结果，任务按对应恢复语义收敛。停止后自有进程和监听释放，无关进程仍在。预览页不能取得业务身份或调用本机管理入口 |
| A5 升级与恢复 | 用约定的旧版基线包建项目并导入素材，记录页面和素材 hash。升级成功后重开。另一次注入迁移失败再恢复。卸下并重新放入 Skill | 成功路径版本链和素材一致，密钥仍可用。失败路径旧程序和旧快照配对恢复。摘要损坏的候选包在迁移前被拒绝。保存迁移版本、前后 hash、恢复日志和备份位置 |
| A6 分发兼容 | 在已有远程 Profile、已有轻量 Skill 的环境验证离线包。另用轻量 wheel 安装和连接远程 Backend | 远程命令不拉起本机进程，本机命令不覆盖远程 Profile。状态能识别发行变体和已修改副本。普通用户复现整个流程，无全局 CLI、依赖下载或命令行明文凭据 |
| A7 本机身份与权限 | 并发首启与中断后重试。用同一创作账户分别走 CLI 与 Editor，验证 Cookie 注销、PAT 撤销、Scope 收窄和移出工作空间。使用第二个 Windows 普通用户核对凭据与管理入口隔离 | 只形成一组身份和默认空间，无管理员权限。Editor 注销后原会话失效，单独撤销 PAT 后 CLI 得到 401，重启后仍需重新授权。权限不足返回 403，预览页不能读取业务资源或管理入口。另一 Windows 用户无法领取本实例凭据。普通 Lite 与远程 Profile 回归通过，留存脱敏响应和授权状态 |

**结果归属。** 主仓保留领域测试和服务契约，CLI 仓保留 `verify_skill_distribution.py` 等轻量分发测试。Windows 安装脚本、验收夹具、VM 快照说明、宿主操作记录和候选包签收清单由发行仓维护。若发现领域或 CLI 缺陷，在对应上游增加最小回归，发行仓更新版本锁后生成新候选包。本计划保留跨仓决策和交付条件，首发后的安装、升级与恢复指南由发行仓维护。
