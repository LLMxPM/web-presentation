# AI 模型调用架构简化规划

> **归档状态（2026-12-06）**：阶段 1–3 已于 2026-12-05 实施并完成门禁验证（提交 `eecc0b2`–`b393d86`），现行规则见[模型配置与能力目录](../../developer/backend/ai-model-configuration.md)与[AI Agent 运行态](../../developer/backend/ai-agent.md)。以下为当时规划原文。

规划日期为 2026-12-05。方向已确定，业务改造待实施。评估基线为 `dev` 提交 `996282166498f5adf49ca8faac69ccffc0b9dabf`，工作区已将 `pydantic-ai-slim` 从 2.26.0 升至 2.78.0。现行行为见[模型配置与能力目录](../../developer/backend/ai-model-configuration.md)和[AI Agent 运行态](../../developer/backend/ai-agent.md)。

## 1. 设计决定

Backend 选择用户有权使用的连接和模型，设定本次调用的预算与意图。Pydantic AI 的原生 Model、Provider 和内置 Profile 负责把意图转换为供应商请求，处理消息、工具、结构化输出、推理参数和响应。接入一个新协议所需的平台改动，应限于依赖、目录白名单和原生构造入口。

Google 遵循相同规则。直接实例化 `GoogleModel`，删除现有 `GoogleCompatibleModel` 和 `$ref` 改写。工具返回经 SDK 的公开调用入口交给模型。厂商字段、模型别名字典、对用户手填固定地址做后缀猜测、失败后换协议或改地址重试都不属于平台职责；但在消费 Models.dev 目录默认地址（Vercel AI SDK 格式）时，目录适配层会做向 Python SDK 契约的确定性前缀/后缀映射。遇到 SDK 尚未覆盖的组合，返回具体的配置或调用错误，后续随上游版本重新验证。[Pydantic AI 模型与供应商](https://pydantic.dev/docs/ai/models/overview/)

## 2. 当前基线

| 已核实的现状 | 对实施的影响 |
| --- | --- |
| 升级后的原始回归记录为 Python workspace 17 项通过，Backend 1868 项通过、2 项失败、16 项跳过、2 条警告。 | 两项失败已定向复现。Google 失败来自平台覆写 SDK 私有方法。工具重试失败来自测试把 `ToolReturnPart(outcome='retried')` 当成成功，平台事件投影也需要读取 `outcome`。 |
| Trace 开启时，旧 `httpx.AsyncClient` 触发弃用警告。当前日志脱敏遗漏 Google SDK 使用的 `x-goog-api-key`。 | 注入 SDK 支持的 `httpx2.AsyncClient`，在共用 Trace 钩子处理凭证脱敏。 |
| 目录模型 DTO 使用 `extra="allow"`，`model_dump()` 已保留嵌套的 `provider.api`。旧白名单过滤掉的模型可能只有供应商原始目录快照，运行时目前只读连接地址。 | 复用既有目录数据，补模型级路由读取和非空库刷新。 |
| 现有解析器手写了多套推理字段，图片理解还单独覆写 DashScope 参数。实测 2.78.0 中 `AlibabaProvider`（DashScope）和 `OllamaModel` 仍静默丢弃统一 `thinking`，且 DashScope 视觉模型开默认思考配结构化输出会报 400。 | 删除其余转换、MiMo 特例上限与调用方视觉补丁，统一消费公开 `ModelSettings`；仅在参数装配层把 DashScope `enable_thinking` 作为待上游补齐后删除的唯一过渡例外。 |

实现入口见[模型解析器](../../../backend/app/ai/pydantic_model_resolver.py)、[协议注册表](../../../backend/app/ai/model_protocols.py)、[目录同步](../../../backend/app/services/ai_model_catalog_service.py)和[运行态解析](../../../backend/app/services/ai_chat_runtime_service.py)。

## 3. 从目录到一次调用

### 3.1 选择原生 Model 与 Provider

继续使用一张服务端白名单。模型声明了 `provider.npm` 时以模型声明为准，缺省时使用供应商声明。未知协议沿用不可选语义。目录字符串只用于查表。表中登记已经安装的 SDK 公开入口，凭证由当前连接显式注入。本轮沿用 API Key 连接，范围限于聊天、历史压缩和图片理解。

| 目录声明 | 目标 SDK 入口 |
| --- | --- |
| `@ai-sdk/openai` | `OpenAIResponsesModel`。官方连接使用 `OpenAIProvider`，实现 Responses 的第三方网关可使用原生 `OpenAICompatibleProvider`（以稳定的 `provider_key` 作为 `name`）。 |
| `@ai-sdk/openai-compatible` | `OpenAIChatModel` 与 `OpenAICompatibleProvider`（以稳定的 `provider_key` 作为 `name`）。已有明确对应 SDK 原生实现的连接直接选用该实现。 |
| `@ai-sdk/google` | `GoogleModel` 与 `GoogleProvider`。 |
| `@openrouter/ai-sdk-provider` | `OpenRouterModel` 与 `OpenRouterProvider`。 |
| `@ai-sdk/anthropic` | 安装 `anthropic` extra 后使用 `AnthropicModel` 与 `AnthropicProvider`。 |

现有 DeepSeek、Ollama 和阿里云连接分别复用 `DeepSeekChatModel`、`OllamaModel`、`OpenAIChatModel` 与对应的原生 Provider。小米走目录声明的通用 Chat 协议。移除平台的 `ReasoningTransport`、MiMo 特例上限、逐厂商 `extra_body` 组装及调用方视觉补丁；仅在参数装配层为阿里云 DashScope（`alibaba` / `alibaba-cn`）保留 `enable_thinking` 作为待上游 2.78+ 支持统一 `thinking` 后即删除的唯一过渡例外，Ollama 在上游支持前仅开放自动档。新 Run 的输出上限统一取模型目录限额与平台 32K 上限的较小值。现有协议标识只要仍可确定原生入口，就可用于读取历史记录。

### 3.2 连接与端点

1. 用户填写的固定地址优先。新连接显式区分“跟随默认地址”和“使用固定地址”，向导与编辑页保留这个选择。旧记录无法区分默认值和人工输入，已有地址按固定地址迁移，空地址按跟随模式迁移。用户可以在连接编辑页切换模式。
2. 跟随模式下，直连 SDK 标准服务时由 Provider 使用内置端点。目录选定了不同的服务或区域时，优先读取模型级 `provider.api`，其次使用该服务的目录默认地址。所选地址须符合 SDK 的 base URL 契约。地址含未展开的模板时，在发起请求前提示填写真实地址。目录更新把凭证目标移到新源站时，需要显式更新连接。
3. 端点透传与目录契约映射：
   - **固定地址模式**：用户填写的 `base_url` 与模型 ID 完全按原值传给 SDK，不做任何后缀改写或猜测。
   - **跟随默认地址模式**：消费 Models.dev 目录 `provider.api` 或默认 `api` 时，由于 Models.dev 遵循 Vercel AI SDK 约定（Anthropic 端点带尾部 `/v1`、Google 端点带尾部 `/v1beta`），而 Python `anthropic` 与 `google-genai` SDK 内部会自动拼接版本路径（实测直接透传会导致 `/v1/v1/messages`、`/v1beta/v1beta/models/...` 404），目录端点适配层仅对目录来源地址按目标协议做确定性后缀映射（`@ai-sdk/anthropic` 去单一尾部 `/v1`、`@ai-sdk/google` 去单一尾部 `/v1beta`），使 `opencode` / `zenmux` / `ofox` 等混合网关开箱即用。
   - 网关别名导致 SDK 无法识别某项能力时，只开放能够表达的选项；调用失败保留可读原因，不据此猜测 URL、模型名或另一种协议。

例如，`opencode` 的 Google 与 Anthropic 模型可以从自身目录项读到与默认 Chat 端点不同的模型级 `provider.api`，经目录适配层的确定性后缀映射后可直接命中正确请求路径；`ofox` 的 `anthropic/claude-opus-4.8` 也保留网关要求的原名，平台不代换官方模型名或指定另一份 Profile。

### 3.3 通用调用设置

沿用现有解析器生成 `ModelSettings`。内容助手首轮和续跑使用本 Run 的模型快照，历史压缩复用该模型对象并单独生成设置。图片理解已有独立的 `image_understanding` 槽位，从该槽位解析模型、凭证和预算，再使用同一设置入口。

| 用途 | 平台表达的意图 |
| --- | --- |
| 主对话及续跑 | 自动档沿用 SDK 默认。显式档位通过统一 `thinking` 表达，候选值取「Models.dev 声明 ∩ 目标协议/Model 类对统一 `thinking` 的支持能力（含 DashScope 过渡例外）∩ 统一字段可表达值」的交集，不强绑定 SDK 硬编码模型名表，避免新模型被误降级为仅自动档；仅在能保证关闭时展示“关闭推理”。 |
| 历史压缩 | 优先生成简短文本。在参数装配层通过统一 `thinking=False`（DashScope 过渡例外同步置 `enable_thinking=False`）请求最低推理开销、不注入缓存，请求输出上限取摘要目标与该 Run 输出上限的较小值。 |
| 图片理解 | 内容助手通过 `analyze_visuals` 交付可信图片引用。图片理解服务在独立调用中向视觉模型传入图片和结构化输出类型，由参数装配层统一使用低推理开销策略（通用 `thinking=False`，DashScope 过渡例外同步置 `enable_thinking=False`）、不注入缓存与视觉模型自己的输出预算。 |

`thinking=False` 对始终推理的模型表示最低可用开销。思考摘要沿用 SDK 默认策略；提示词缓存通过 2.78 公开的 `ModelSettings.cache` 控制——仅在主对话且直连官方 Anthropic、OpenRouter 与官方 OpenAI Responses 端点时默认启用 `cache=True`（避免 Anthropic 默认不缓存导致多轮成本与首字延迟偏高），历史压缩、图片理解及第三方兼容网关不主动启用。前端只展示后端返回的 `reasoning_choices`。新 Run 遇到统一字段无法表达的选项（如精确 `budget_tokens`）时，在提交时明确提示，保留该模型的自动档。[SDK 推理设置](https://pydantic.dev/docs/ai/capabilities/thinking/)

用户高级设置仅允许平台已公开的通用字段。连接、凭证、预算、推理和会话状态由平台管理，保存配置和恢复快照使用同一校验。Responses 延续平台本地保存历史的约定，使用 HTTP 和 `openai_store=False`，每轮由 SDK 从平台历史组装输入。这里设置的是数据存储策略。[Responses 会话与存储](https://pydantic.dev/docs/ai/models/openai/)

### 3.4 Agent 侧需要修改的地方

当前已有单一内容助手。Runner 通过 `Agent.iter()` 执行模型与工具，平台把 SDK 事件写入 SSE、工具账本和会话历史。以下改动集中在这条共享路径，各供应商共用。

| 位置 | 已核实的问题与实施要求 |
| --- | --- |
| 调用入口与压缩 | 直跑、后台执行、人工继续、外部 Batch 自动续跑分别装配模型与 settings。它们应共用主对话装配入口。Runner 目前把主对话 settings 原样交给压缩服务，后者仅覆写 `max_tokens`。改为给压缩服务和图片理解按用途生成独立设置，保留现有压缩时机和确定性摘要回退，移除图片理解服务内的 DashScope 参数覆写补丁（由参数装配层统一收口）。[会话执行](../../../backend/app/ai/session_facade_pydantic.py) · [直跑与续跑](../../../backend/app/ai/session_facade_stream.py) · [Runner](../../../backend/app/ai/pydantic_runner.py) · [历史压缩](../../../backend/app/ai/history_compression.py) · [图片理解](../../../backend/app/services/image_understanding_service.py) |
| 工具事件与账本 | SDK 的调用事件带 `args_valid`，返回事件带 `outcome`。参数校验失败仍会发出一对事件。校验失败应记录为该尝试需要修正，不能记为执行成功。`args_valid=None` 也可能表示回填已有外部结果或本步跳过调用，要结合原调用与返回处理，避免重复登记执行。拒绝、失败、中断和平台工具主动返回的可恢复错误沿用对应的业务语义。SSE、工具账本、刷新后的时间线应一致。工具重试由 SDK 驱动，Run 可以继续。[事件投影](../../../backend/app/ai/pydantic_event_projection.py) · [工具账本](../../../backend/app/ai/platform_runtime.py) · [时间线回放](../../../backend/app/ai/run_timeline_build.py) |
| 历史恢复与摘要 | 通过 `ModelMessagesTypeAdapter` 先识别旧 `retry-prompt` 的含义，再在平台上清理和配对。工具重试保留原调用 ID，无工具的 `RetryFeedbackPart` 保留为模型反馈。当前清理会丢弃旧的无工具反馈，压缩会把新的 `retried` 记作普通返回，从错误账本补建的 `ToolReturnPart` 又默认标为 `success`。修复这三处并沿用账本中可核实的执行结果。历史留存与恢复沿用 SDK 消息，保留签名、提供方元数据和工具调用 ID。[历史清理](../../../backend/app/ai/message_history.py) · [失败恢复](../../../backend/app/ai/message_history_recovery.py) · [压缩输入](../../../backend/app/ai/history_compression_input.py) |
| 运行错误、用量与测试模型 | 平台错误码优先从 SDK 公开异常归类。压缩阈值使用最后一次有效模型响应的输入与输出，缓存、推理用量作为明细，避免重复计数。E2E 的 FunctionModel 和工具桥接单测也要按 SDK 的重试语义判断，否则测试会提前报告成功。[运行错误](../../../backend/app/ai/run_errors.py) · [上下文用量](../../../backend/app/ai/context_usage.py) · [测试模型](../../../backend/app/ai/testing/agent_function_model.py) |

### 3.5 暂停、续跑与验收证据

新 Run 冻结连接 ID、端点身份、模型 ID、原生入口、预算和推理选择。后台首次执行和后续恢复均按快照找回原连接，复核访问权限、启停状态与凭证目标。同一连接可以使用轮换后的密钥。连接改绑或目标变更时给出明确错误，目录上下架只影响新的模型选择。

用户确认继续使用 `DeferredToolResults.approvals`，问答和外部任务通过 `calls` 回填。外部协调器已经用 `task.deferred_tool_call_id` 对应 SDK 调用，并在写入时复核租约。外部结果按批次续跑。平台收到模型响应并保存可恢复历史后，再确认 Requirement 已消费。当前 `safe_new_messages()` 会在序列化异常时返回空列表，这个边界需要显式区分“序列化失败”与“合法空历史”，避免以空增量覆盖最近检查点或提前消费结果。展示用的 SSE 文本与模型用的消息历史各沿用自己的入口。[人工恢复](../../../backend/app/ai/session_facade_helpers.py) · [外部协调器](../../../backend/app/ai/external_task_queue.py) · [SDK 的 deferred tools](https://pydantic.dev/docs/ai/tools-toolsets/deferred-tools/)

以下为 2.78.0 工作区的审阅结果，供实施时对照。

- **重试。** 离线 FunctionModel 连续两次给出非法参数，第三次更正，第四次请求结束。工具函数实际执行一次。SDK 返回两次 `retried`、一次 `success`，当前平台发出三次 `tool.completed`，无账本的压缩结果也将三次均记为 `returned`。验收须同时核对执行次数、实时事件、账本与摘要。
- **历史回放。** 用原生 Responses Model 与模拟 HTTP 传输执行一次工具调用，并将历史经过平台序列化和恢复后开始下一轮。三次请求均使用 `store=false`，未发送 `previous_response_id`。工具结果与调用 ID 匹配，合成的加密推理内容在恢复后仍能回传。该样本支持复用 SDK 消息格式。实施时还需覆盖流式暂停恢复、压缩保留的工具调用与返回、同会话换模型时由 SDK 选择可重放的元数据，以及序列化失败时的结果消费边界。
- **现有回归。** 九项定向测试中八项通过，涵盖人工暂停与回放、多次续跑、拒绝、可恢复工具错误、完成后压缩、外部 Batch 交接、续跑失败保留结果和独立视觉调用。失败的一项是仍把任意工具返回当成成功的桥接单测。保留单一 Agent 的提示词、业务工具规格和权限检查，继续用这些场景验收。[Runner 测试](../../../backend/tests/integration/test_ai_pydantic_runner_smoke.py) · [批次续跑测试](../../../backend/tests/integration/test_ai_external_task_queue.py) · [工具桥接测试](../../../backend/tests/unit/test_pydantic_tool_bridge.py)

## 4. 实施顺序与验收

| 阶段 | 改动 | 退出条件 |
| --- | --- | --- |
| 1 · 删除现有补丁 | 移除模型子类、多余推理字段转换与调用方视觉补丁，接入统一设置（保留 DashScope 过渡例外在参数装配层收口）。同步修正工具事件、历史恢复与压缩、E2E 测试模型和 Trace 脱敏。 | 两个基线失败消失。非法参数测试证明工具只执行一次，事件、账本、回放和摘要均反映两次重试。压缩与视觉各用其用途预算和低推理设置（含 DashScope），假密钥不会出现在 Trace 中。 |
| 2 · 切换目录路由与 Responses | 新增端点来源语义、跟随模式下目录后缀映射与快照恢复，开放原生 Responses。规则更新时触发一次完整目录同步，避免旧 ETag 返回 `304` 时遗漏新增模型。新配置与存量迁移分别验收。 | 覆盖旧库、空库、固定地址和模型级地址（含混合网关 Google 路径无重复 `/v1beta`）。验证本地保存的历史可在工具调用和暂停恢复后继续使用，续跑仍绑定原连接。 |
| 3 · 开放原生 Anthropic | 更新依赖与根锁文件，在同一张表登记 Messages 入口。复用前两阶段的配置、运行和测试路径。回写模型配置、Agent 运行态及仓库协作规范。 | 通过公开入口验证消息、工具、默认 `cache=True` 与 Usage，使用共享样本检查混合网关的确定性 `/v1` 映射、最终请求路径与模型 ID 原值。 |

**存量升级。** 在移除旧参数装配前，识别含旧方言字段、精确思考预算或仅支持 Chat 的现有代理连接。可以等价映射的配置沿用原语义，Chat 代理可继续通过原生 Chat 入口使用。需用户调整的配置保留原值和原因，直至重新选择。已暂停或等待外部任务的 Run 按原快照续跑，依赖已移除语义的在旧版本完成后切换。回退时已签发的新协议 Run 仍需由能识别其快照的版本执行。

**测试边界。** 测试关注平台选择了哪个入口、传入什么配置，以及用户最终看到的工具结果和错误。协议样本共用测试入口，使用模拟传输检查平台承诺的行为。SDK 私有方法、各代模型的请求字段快照和各网关 URL 改写不列入平台测试。

各阶段运行 `pnpm run test:backend`，升级或增加 SDK 依赖时同时运行 `pnpm run test:python-workspace`。改动 HTTP DTO 时先运行 `pnpm run codegen:editor-api`，再运行 `pnpm run test:contracts:generated`。涉及连接表单和推理选项的阶段同时运行 `pnpm run test:editor:gate`。收尾运行 `pnpm run test:repository` 检查文档和仓库契约。其余门禁按[仓库测试矩阵](../../../.agents/skills/dev-start-test/references/testing-matrix.md)选择。
