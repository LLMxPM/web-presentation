# AI 模型配置、协议与能力目录

## 1. 数据域隔离与核心约束

聊天模型与图片生成在 Backend 持久层与执行层保持隔离，前端通过统一的「核心能力用途 + 连接树」工作台协同管理：

- **聊天域**：使用 `ai_chat_provider_configs`、`ai_chat_model_configs` 与 `ai_chat_slot_bindings`（槽位包含 `agent_coordinator` 内容助手与 `image_understanding` 图片理解）。
- **生图域**：使用 `ai_image_provider_configs`、`ai_image_model_configs` 与 `ai_image_slot_bindings`（唯一槽位 `image_generation` 图片生成），图片任务只读取图片域配置。
- **同作用域约束**：个人模型只能关联个人连接，全局模型只能关联全局连接，禁止跨作用域挂载（后端强校验，HTTP 400 拒绝）。
- **仅目录白名单供应商**：不再支持「自定义 OpenAI-compatible」供应商连接，聊天供应商只能从 Models.dev 白名单目录选择，生图供应商来自 Backend 代码注册表（`image_provider_catalog.py`）。

## 2. Models.dev 目录同步与协议注册表

Backend 每 24 小时从 `https://models.dev/api.json` 拉取目录，经大小限制、Schema 校验和协议白名单映射后，原子写入 `ai_chat_provider_catalog` 与 `ai_chat_model_catalog`。同步失败保留上一版目录，下架项标记为 `is_current=false` 但不删除用户历史配置。管理员可调用 `POST /api/ai/model-catalog-sync` 手工触发刷新；空库启动时会载入最小内置目录。

Models.dev 只提供身份和能力事实，不动态加载外部 SDK。`backend/app/ai/model_protocols.py` 是协议适配规格与槽位定义的单一事实源：

- 供应商级和模型级 `npm` 通过白名单映射到受支持协议 `protocol_key`（如 `openai_responses`、`anthropic_messages`、`openai_compatible_chat`、`openrouter_chat`、`google_chat` 及 DeepSeek / Alibaba / Ollama 原生兼容入口），模型级声明优先；`@aws-sdk` / Amazon Bedrock 等未开放协议仍不对外暴露，历史 `openai_chat`、`xiaomi_openai_compatible` 仅保留读兼容，不用于新目录入口。
- `ai_chat_model_catalog.protocol_key` 与 `ai_chat_model_configs.protocol_key` 保存最终生效的模型级协议；`pydantic_model_resolver.py` 与 `llm_http_trace.py` 严格按 `protocol_key` 分发至 Pydantic AI 原生 `Model`/`Provider` 与 `httpx2` Trace 脱敏。
- `ai_chat_provider_configs` 显式区分 `endpoint_mode`（`follow_default` 跟随目录默认 / `fixed` 使用固定地址）与 `credential_origin`（凭证绑定源站）：
  - `fixed` 模式下保存并原值透传用户填写的 `base_url`，不做任何前缀或后缀改写；
  - `follow_default` 模式下不把目录默认 URL 写入连接 `base_url`，运行时优先读取模型级 `provider.api`，其次读取供应商目录默认地址，仅在目录来源解析时按目标协议做确定性后缀映射（Google 去单一尾部 `/v1beta`、Anthropic 去单一尾部 `/v1`）；
  - 未展开模板地址（如 `{resource}`、`${VAR}`、`<host>`）在配置及发起请求前直接拒绝；目录更新导致默认请求源站变更时，为保护已有 API Key 不发往新源站，运行时触发 `AI_LLM_CREDENTIAL_ORIGIN_DRIFT` 拦截，需用户到 AI 设置重新确认保存或改用固定地址；
  - `ai_model_catalog_sync_state.rule_version` 记录规则指纹 `CATALOG_RULE_FINGERPRINT`，指纹变更时后台/启动逻辑会先基于已存快照离线重投影，并在在线同步时跳过周期缓存与 `If-None-Match` (`304`) 触发全量更新。

## 3. 服务端 API Key 安全复用

为避免同厂商或跨领域（如 `openai` ↔ `openai_image`、`alibaba` ↔ `dashscope_image`、`openrouter` ↔ `openrouter_image`）重复粘贴密钥，创建或更新聊天/图片连接时支持传入 `copy_api_key_from: { domain, provider_config_id }`：

- **强同作用域与权限校验**（`backend/app/services/ai_api_key_copy.py`）：源连接与目标连接必须在相同作用域（`personal -> personal` 要求当前用户为所有者，`global -> global` 要求平台管理员且源连接配置了有效密钥），禁止普通用户借复用接口复制或读取全局连接密钥。
- **零明文暴露**：服务端解密源连接的 Fernet 密文后立即重加密写入目标连接，响应体仅返回脱敏摘要 `api_key_masked`。

## 4. 模型能力、有效预算与推理策略

模型客观能力按「目录基线 → `capability_override`」在服务端统一合并（`backend/app/services/ai_chat_capability_resolver.py`）。平台预算计算与推理枚举选择同样收口于服务端，前端直接消费接口下发的只读结果，不再自行计算比例或控制档位矩阵：

- **`effective_budget`**：聊天输入预算采用模型目录 `input_tokens` 限制；单次响应输出上限固定封顶 `32,768` tokens（若模型硬件上限更小则从严）；同时返回上下文触发阈值与压缩目标阈值，供历史压缩与详情展示统一使用。
- **`reasoning_choices`**（`backend/app/ai/reasoning_controls.py`）：依据当前模型 `reasoning_options` 与 `protocol_key` 对统一 `ModelSettings.thinking` 的支持能力计算可用模式（`auto` / `effort` / `disabled`）、可用 `effort_options` 及 `supports_explicit_disable`（仅在能确保关闭时展示“关闭推理”）。新 Run 提交已移除的精确 `budget_tokens` 时显式拒绝；Ollama 在上游支持统一 `thinking` 前仅开放自动档；阿里云 DashScope（`alibaba` / `alibaba-cn`）在参数装配层保留 `enable_thinking` 作为待上游补齐统一 `thinking` 后移除的唯一过渡例外。
- **用途隔离的 `thinking` 与 `cache` 策略**（`backend/app/ai/pydantic_model_resolver.py`）：
  - 主对话与续跑：消费统一的 `thinking` 档位；仅当直连官方 OpenAI Responses、OpenRouter 或 Anthropic Messages 端点时默认启用 `cache=True`，兼容网关不默认注入；Responses 统一注入 `openai_store=False`，由平台本地保存消息历史与加密推理摘要；
  - 历史压缩（`history_compression`）与图片理解（`image_understanding`）：在参数装配层按用途统一装配低推理开销（`thinking=False`，DashScope 同步置 `enable_thinking=False`）且不注入提示词缓存。
- **Run 不可变快照**：新 Run 发起时固化连接 ID、端点模式、源站与 URL、模型 ID、协议、`reasoning_choices` 与 `effective_budget`，并在受管配置白名单（`PROTECTED_ADVANCED_CONFIG_KEYS` / `MANAGED_ADVANCED_NESTED_KEYS`）内阻止 `advanced_config` 覆盖系统预算、存储或思考字段；目录后续更新或下架不改变进行中或可恢复 Run，恢复时仅复核权限、启停、连接未改绑与凭证源站未漂移。

## 5. 槽位读取与回退语义

`GET /api/ai/chat-model-bindings/{slot}` 与 `GET /api/ai/image-model-bindings/image_generation` 缺省返回当前用户的生效绑定（个人优先，个人未设置时继承全局默认，`inherited_from_global=true`）。

- 显式传入 `scope=personal|global` 时，只返回该作用域下的原始绑定，不触发继承回退；未配置则返回 `model_config_id=null`、`binding_ready=false`。
- 显式读取或更新 `scope=global` 仅允许平台管理员（普通用户返回 HTTP 403 `AI_CHAT_GLOBAL_ADMIN_REQUIRED` 或 `AI_IMAGE_GLOBAL_ADMIN_REQUIRED`）；非法 `scope` 返回 HTTP 422。
- **槽位同作用域保存校验**：向某作用域写入槽位绑定时，目标模型必须归属同一 `scope`（例如个人设置提交个人槽位绑定只能绑定个人模型；清空绑定传 `model_config_id: null` 后即自动恢复继承全局）。

## 6. 精简迁移与重置维护

结构收口迁移（`20261204_0100_streamline_ai_model_configs.py`）会一次性清空旧模型连接/配置、槽位绑定、AI 会话、Run 与持久化任务表，不迁移历史冗余记录；用户账号、工作空间、项目、页面、组件、资源、Models.dev 目录缓存、提示词/工具/规范覆盖和已生成图片文件均保留。

需要在测试环境或故障恢复时再次清理模型与 AI 运行态配置，应先停止后台任务再运行：

```powershell
uv run --project backend python -m app.scripts.reset_ai_model_configuration --confirm RESET_AI_CONFIGURATION
```

## 7. 凭证加密与密钥轮换

数据库中的供应商 API Key 使用 `AI_SECRET_ENCRYPTION_KEY`（Fernet 对称密钥）加密存储。若需更换密钥或从示例占位值升级为安全随机密钥，禁止直接改完环境变量就覆盖重启；请按 [AI 凭证密钥轮换与迁移指南](./ai-secret-rotation.md) 执行平滑重密脚本。
