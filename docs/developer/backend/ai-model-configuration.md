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

- 供应商级和模型级 `npm` 通过白名单映射到受支持协议 `protocol_key`（如 `openai_chat`、`openai_compatible_chat`、`openrouter_chat`、`google_chat`），模型级声明优先；`@ai-sdk/openai` Responses API、Anthropic、Bedrock 等未开放协议不对外暴露。
- `ai_chat_model_catalog.protocol_key` 与 `ai_chat_model_configs.protocol_key` 保存最终生效的模型级协议；`pydantic_model_resolver.py` 与 `llm_http_trace.py` 严格按 `protocol_key` 分发请求与日志脱敏。
- 连接层不再冗余存储协议或认证模式；`ai_chat_provider_configs` 仅保存规范化 `provider_key`、显示名、加密 API Key、可选 `base_url` 与启用状态。

## 3. 服务端 API Key 安全复用

为避免同厂商或跨领域（如 `openai` ↔ `openai_image`、`alibaba` ↔ `dashscope_image`、`openrouter` ↔ `openrouter_image`）重复粘贴密钥，创建或更新聊天/图片连接时支持传入 `copy_api_key_from: { domain, provider_config_id }`：

- **强同作用域与权限校验**（`backend/app/services/ai_api_key_copy.py`）：源连接与目标连接必须在相同作用域（`personal -> personal` 要求当前用户为所有者，`global -> global` 要求平台管理员且源连接配置了有效密钥），禁止普通用户借复用接口复制或读取全局连接密钥。
- **零明文暴露**：服务端解密源连接的 Fernet 密文后立即重加密写入目标连接，响应体仅返回脱敏摘要 `api_key_masked`。

## 4. 模型能力、有效预算与推理策略

模型客观能力按「目录基线 → `capability_override`」在服务端统一合并（`backend/app/services/ai_chat_capability_resolver.py`）。平台预算计算与推理枚举选择同样收口于服务端，前端直接消费接口下发的只读结果，不再自行计算比例或控制档位矩阵：

- **`effective_budget`**：聊天输入预算采用模型目录 `input_tokens` 限制；单次响应输出上限固定封顶 `32,768` tokens（若模型硬件上限更小则从严）；同时返回上下文触发阈值与压缩目标阈值，供历史压缩与详情展示统一使用。
- **`reasoning_choices`**（`backend/app/ai/reasoning_controls.py`）：依据当前模型 `reasoning_options` 与 `protocol_key` 计算可执行模式（`auto` / `effort`）与可用 `effort_options`。通用 OpenAI-compatible 协议仅开放目录显式声明的标准 `effort`，供应商特有 `toggle` / `budget` 仍需专用协议转换器。
- **Run 不可变快照**：新 Run 发起时固化解析后的协议、`reasoning_choices` 与 `effective_budget`，并在受管配置白名单（`PROTECTED_ADVANCED_CONFIG_KEYS` / `MANAGED_ADVANCED_NESTED_KEYS`）内阻止 `advanced_config` 覆盖系统预算或思考字段；目录后续更新不改变进行中或已完成的 Run。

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
