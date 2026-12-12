# 并发编辑与撤权

[返回方案](./README.md) · [成员与接口](./membership.md) · [实施与验收](./delivery.md)

> 本文记录实施前的方案与验收目标。[交付记录](./progress.md)列出了实际实现、契约与仍待实测的场景。

目标有两个。**已获权的成员不能用陈旧草稿无意覆盖他人修改，已经失权的成员不能靠旧任务继续写。** 以下均为拟实施规则。

## 1. 统一动作授权

Backend 建议增加 `WorkspaceAccessService`，通过 `require(actor, workspace_id, action)` 返回当前空间、成员、允许动作及授权版本。复用同一策略生成列表过滤条件、详情投影和 Editor 能力。`actor` 由可信登录态、外部鉴权上下文或持久化任务发起人构造，不接收请求体自报角色。

| 调用面 | 要落实的检查 |
| --- | --- |
| 内部 API | 从 [dependencies.py](../../../../backend/app/api/dependencies.py) 和各领域服务进入。区分读取、已保存内容预览、候选代码执行、内容编辑、删除、治理、个人操作。服务层再次覆盖 AI 和内部复用路径。`user_id=None` 的内部读方法不得被用户入口当作授权成功 |
| 列表和搜索 | [空间](../../../../backend/app/repositories/workspace_repository.py)、[项目](../../../../backend/app/repositories/project_repository.py)、[页面](../../../../backend/app/repositories/page_repository.py)、[组件](../../../../backend/app/repositories/workspace_component_repository.py) 共用可见性谓词，先过滤再 count、排序、分页。覆盖未传空间的总览、关联名称、搜索、引用关系、建议资产、历史与下载 |
| 对象与批量 | 从真实对象反查空间，校验路径、请求体、Header、上级项目、路由、页面和依赖一致。两个空间均有权也不能混用。混入无权项先整批拒绝，已授权项的业务失败保留各入口原有逐项或原子语义 |
| 移动与导入 | [ProjectService](../../../../backend/app/services/project_service.py)、[PageService](../../../../backend/app/services/page_service.py) 和 [WorkspaceComponentService](../../../../backend/app/services/workspace_component_service.py) 的更新分支均要检查 `workspace_id`。源或目标涉及协作空间时禁止直接改归属，返回 `409 WORKSPACE_MOVE_UNSUPPORTED`。沿用同空间复制和已有包导入导出，导入必须验证源码、依赖、冲突覆盖和目标权限 |
| 间接写入 | 审查按状态归档、模板覆盖、字体级联删除、默认主题 key 变更、组件批量升级、页面归档清理路由、预览释放及 GET 触发的补建逻辑。按最终副作用判定，单看 HTTP 方法会漏掉这些路径 |

以[首版矩阵](./README.md)作为产品依据。后端只保留一套角色到动作映射。按实际注册路由和外部 operation 建覆盖测试，未分类工作空间动作默认拒绝。平台公开接口、平台治理、个人设置、受信内部回源各按原有身份明确排除。运行态 `permissions` 是界面提示，不能替代写入时校验。

### External API 与 CLI

- 在 [OPERATION_REGISTRY](../../../../backend/app/core/external_operations.py) 给空间操作标注所需动作，沿用 Scope 的 `all/any`。由 [dependencies_external.py](../../../../backend/app/api/dependencies_external.py) 和 [capabilities](../../../../backend/app/api/routes/external/workspaces.py) 共用判定。允许范围取**当前账号与空间状态、成员角色、令牌空间范围、Scope、目标对象规则的交集**。不能由读 Scope 推断允许发起截图等有副作用的操作。
- [whoami](../../../../backend/app/api/routes/external/system.py) 已返回成员角色，工作空间列表、详情、能力和 PAT 创建/编辑校验须统一排除删除、冻结和失效成员。`scopes` 仍描述凭证本身，`operations` 才是空间内可执行操作。对象级例外在执行时再查。外部接口首版不开放成员治理。
- 保留 [PAT 设置页](../../../../editor/src/views/AccountAccessTokensView.vue) 的“当前及未来加入”语义。接受邀请前提示全空间 PAT 可能立即获得对应权限，提供管理链接。指定空间 PAT 不自动增加其他空间。若绑定仍存在，重新加入原空间时旧 PAT 可按**新角色**发新请求，撤销令牌可永久阻断。邀请方不得看到对方的 PAT 详情。
- 保留 `INSUFFICIENT_SCOPE`、`WORKSPACE_NOT_AUTHORIZED`、`PERMISSION_DENIED` 和原有对象 403/404 语义。按[双入口隔离用例](../../../../backend/tests/integration/test_dual_entry_workspace_isolation.py)回归。动态 Mutation 查询、取消和 retry 除当前空间权限外要匹配发起人，禁止读取同事的提交详情。幂等重放先鉴权，沿用用户、空间、操作和 key 的唯一性，不向失权者重放旧响应。
- 独立 CLI 仓跟进角色展示、能力发现、编辑基线及冲突提示。[CLI OAuth 计划](../cli-oauth-implementation-plan.md)按显式授权空间执行，未来接入复用动作策略。后续 MCP 也需按有效能力披露工具，不纳入本次实现和验收。

## 2. 防止多人覆盖

现有 [PageUpdateRequest](../../../../backend/app/schemas/page.py) 和 [WorkspaceComponentUpdateRequest](../../../../backend/app/schemas/component.py) 没有客户端保存基线。页面版本链的短事务锁能保护版本号分配，仍可能将过时的完整源码作为新版本写入。[可视化编辑](../../../../backend/app/schemas/page_visual_edit.py)、AI 和部分外部写入已使用基线，可以复用。

**比较用户实际读过的内容。** 在读取响应增加对应基线，编辑期间固定保存初始值。下表为建议的最小粒度，已有更具体的冲突码保持不变。

| 对象与操作 | 基线及原子检查 |
| --- | --- |
| 页面源码、可视化编辑、版本恢复 | 读 `current_version_no`，提交 `base_version_no`。在 `lock_page_version_chain` 后刷新并比较，再创建版本。恢复以当前版为基线，另传要恢复的历史版号 |
| 页面标题、摘要和备注 | 轻量 `update_metadata` 不创建源码版本。增加 `metadata_revision`，改动对应字段时递增。整页表单同时发送源码和元数据时两个基线都要检查。截图更新不影响这两个值 |
| 组件草稿、预览 Schema、发布与恢复 | 保留 `base_draft_hash` 和各入口现有发布基线字段。补 `draft_revision` 覆盖内容、Schema、类型、元数据和发布状态。发布必须对应操作者最后检查过的草稿，不能发布同事刚换的内容 |
| 项目配置、路由树 | 分别返回 `config_revision`、`routes_revision`，整表替换比对对应值。归档页面、复制并挂路由、调整顺序等间接改变路由树的操作也递增后者。只改页面正文不影响路由版本 |
| 可编辑资产与文件替换 | 保留 `expected_file_hash`，覆盖上传也必须指定目标和读取时的 hash。同名新建发生竞争时提示冲突，不能静默走覆盖路径 |
| 主题、样式、字体、资源元数据及其他整表写入 | 对每个会被覆盖的实体或集合返回 `revision`，写入带 `expected_revision`。多对象升级或覆盖导入校验预检时的目标清单与基线，任一目标已变则重新展示影响范围 |

1. 先校验权限，再比较版本。通过条件更新或锁内重读保证检查、业务修改、版本递增和历史记录同事务完成。缺基线建议 `409 EDIT_BASE_REQUIRED`，过期建议 `409 EDIT_CONFLICT`，仅向仍有读取权限的人返回对象、当前基线、最后修改人摘要及时间，不回传他人的未保存内容。
2. Editor 当前对象前台可每 30 秒及重新聚焦时检查版本，建议聚合为 `GET /api/workspaces/{w}/editing-state?kind=page&id=...`，仅返回本人能力、对象基线和最后编辑摘要，未指定对象时只刷新权限。无本地改动可刷新，有改动只提示。冲突比较初始、本地、最新三份内容，另存为新页默认不挂路由。切换、断线重连或自动保存都不得替换旧基线再自动重试。
3. 首次成员加入后，所有覆盖式写入强制基线，包含所有者、老标签页、旧 CLI、AI 工具和延迟任务。个人空间先兼容，已有客户端传基线即检查。对从未共享到首次共享之间的在途写入，按最终提交时的空间状态检查。拒绝 [外部组件 edits](../../../../backend/app/api/routes/external/components.py) 用服务端最新值补缺失草稿 hash 的做法。
4. 外部 v1 增量返回基线和能力标志，先升级 CLI 和工具规格，再开放共享。新字段仅在协作空间条件必填，旧客户端缺失时明确提示升级。原请求指纹纳入基线及字段存在性。同键同载荷成功重放不重写，修改基线属于新意图，需重新确认并生成新 key。单纯归档继续按当前状态与权限校验。页面归档在锁内移除对应绑定并递增路由版本，不能用旧路由树覆盖。

## 3. 撤权生效点

以成员变更事务提交为界。新业务请求按新权限执行。先完成提交的成果保留，后提交的旧授权写入必须失败。已送到浏览器或第三方的内容无法撤回。短期票据另有明确的最长生效窗口。

### 同步和后台写入

保存发起人的 `user_id`、`workspace_id`、业务动作与授权版本三元组 `(user.access_version, workspace.access_version, member.revision)`。普通请求使用请求内快照，任务持久化在原始 Run 或 Job 上，子任务按不可变关联继承。成员 A 的角色变化只使 A 的旧权限失效，不取消 B 的编辑。

1. 在校验请求、确认执行、受理任务时取得权限和编辑基线。慢调用和远程渲染在写事务外执行。已有任务在读取业务输入、派发、恢复和发布结果前复查发起人。
2. 最终短事务先按[统一顺序](./membership.md)取得授权相关行，重读实时权限及三元组，然后复核对象归属、编辑基线和既有任务租约。所有会落库的副作用都要经过这一步，包含创建新任务和提升产物指针。复核后不得中途提交再继续写。
3. 如果移除先提交，即便原用户很快重新接受邀请，旧任务也不得写回。复用领域已有失败或取消终态，建议原因码 `WORKSPACE_ACCESS_CHANGED`，禁止自动重试。清理、结算和写终态使用受限的系统路径，不得因用户已失权导致任务永久占槽。若业务提交先完成，撤权等待该事务结束，返回成功后不会再有这次授权下的迟到写入。
4. 普通登出、CLI 退出、短期凭证过期与**成员资格变化**分别处理。已经合法受理的 Job 沿用既有生命周期，重新查询或操作要用当前有效凭证。任务不能保存凭证明文或从数据库找一个所有者代执行。

| 路径 | 处理约束 |
| --- | --- |
| 内容助手 | [会话与 Run](../../../../backend/app/models/ai_agent_runtime.py) 按用户和空间双重隔离，消息、附件、工具结果、确认、SSE 回放与订阅逐一覆盖。只读成员不新建或续跑 Run。使用发起人的个人或平台已授权模型，告知会把所选内容送给模型，不共享个人模型配置 |
| AI 异步 | 入口、[工作集](../../../../backend/app/services/agent_work_scope_service.py)、工具和各独立 Session 传播授权。与 `AgentRunWriteFence`、进程围栏和 Batch 租约合并校验。`paused`、`waiting_external`、图片轮询和自动续跑失权时终结对应 Run/Requirement/Task/Batch，不消费迟到结果、不再请求模型，SSE 在下一批事件或心跳前重新校验 |
| AI 披露 | 从 [tool_specs.py](../../../../backend/app/ai/tool_specs.py) 维护基线字段与动作约束。模型读取对象时带回可提交的版本，禁止用调用时最新值补旧输入。保留工具组、归档确认、无永久删除的边界，不增加成员管理工具 |
| 外部 Mutation、构建、回填 | 用实际发起人和当前对象校验。即使编译或上传已完成，仍需授权版本和现有 `attempt_id` 同时成立才可提升产物。失效临时文件交既有清理机制处理。构建结果可共享，私人请求与完整任务载荷不共享 |
| 截图复用 | [截图服务](../../../../backend/app/services/page_screenshot_job_service.py) 会按页面、版本、配置和视口复用活跃任务。建议首版保留去重，记录有效请求人与各自的权限版本。仅撤销失权人的订阅。至少一名仍有发起权的原请求人有效才可发布，共享任务取消只移除本人的请求。若未实现多请求人记录，试点先按发起人和权限版本隔离任务并同步调整唯一索引 |
| Editor 与缓存 | 业务缓存和[会话选择键](../../../../editor/src/components/agent/agent-session-scope.ts)带用户和空间，避免同浏览器换号串用。失权后阻止过期响应回填，关闭旧 iframe、停止 SSE、轮询与自动保存，清理对应本地数据。只清目标空间，不注销其他空间 |

### 已签发的预览及构建票据

[当前预览机制](../../runtime-integration/preview/README.md)使用短期持有式票据。`TokenService` 的预览票据主体是 artifact，续签会重新鉴权，但撤销关系不会使已签名的票据自动过期。[构建代理](../../../../backend/app/api/routes/build_artifacts.py)还支持专用 Cookie。只清 Editor 缓存无法完成撤权。

建议用户票据绑定发起人及授权版本，**新签发、续签、Backend 直接文件请求在撤权提交后立即拒绝，Runtime 对旧票据的再次联网读取最长放行 30 秒**。30 秒是拟验收上限，需实测。具体设计如下。

- 个人候选、未提交源码预览的续签和主动释放限创建者。已保存内容也由每位访问者独立签发，共享底层不可变内容时分离每人的授权记录。正式分享入口仅复制工作台地址。持有式票据在合法有效期内仍可被持有人使用。
- Backend 在宿主页、预览素材、构建代理、下载和 P 换 S 前复验权限，包含重定向前、条件请求、`HEAD`、`Range`、`304` 和命中对象缓存的路径。失效返回现有隐藏错误及 `no-store`。私有响应要求重新验证，旧长缓存、暂停中的媒体和已缓存字节不承诺可撤回。
- Runtime 本地验签并核对版本后，复用[内部换票](../../../../backend/app/api/routes/internal_runtime.py) `POST /internal/runtime/preview-service-token`，提交 `{preview_token}`。Backend 核对范围、主体和实时权限，沿用成功响应，失权拒绝换票。将[现有服务票据缓存](../../../../runtime/src/core/plugins/runtime-preview-service-token.ts)从单独按 artifact 命中调整为按 artifact 和完整 P 的摘要命中，合并同一票据的并发检查。
- 换票成功只可复用到**本次检查开始后 30 秒**或 P、S 到期三者中最早的时间，不滑动延期。超时或服务不可达且无有效结果时拒绝。所有用户预览请求先走该检查再交付 HTML、模块、热更新或命中内容缓存。请求头附带的 S 不能作为成员资格证据，不能靠旧 S 延长 P 授权。
- [Runtime](../../../../runtime/src/core/plugins/runtime-saas-preview.ts) 不连接业务数据库，浏览器和 Renderer 仍用 P，内部回源仍用 S。Renderer 与系统诊断按受信 attempt 绑定，不能用“缺少用户字段”推断系统身份。旧版无绑定票据在切换时统一失效，提示重新打开。全链路避免记录票据和包含票据的 URL。
- 继续遵守[预览源站隔离](../../../deployment/production/env-vars.md)和 [Lite 隔离决策](../../../deployment/operations/lite-scale-and-isolation.md)。同主机名模式下页面代码共享业务源站权限，角色检查不能阻止页面借浏览者的权限执行操作。建议关闭隔离的受信私有部署默认不开放新邀请，需部署者显式确认全员与源码互信后启用。Lite 面向互不信任的作者前须重新评审执行隔离。
