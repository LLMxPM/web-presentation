# Demo 使用说明

## 访问方式

- Demo 地址：[https://wp-demo.inputloom.com](https://wp-demo.inputloom.com)
- 账号：`Demo`
- 密码：`Demo123456`

Demo 环境用于功能体验，部署在海外轻量服务器上，访问速度和稳定性可能受网络环境影响；同时环境可能被多人共用或定期清理，不建议上传敏感资料、正式客户数据或需要长期保存的内容。

Demo 环境**不预置在线模型额度**，推荐优先使用下方 **`wp` CLI 配合本地桌面 Agent** 体验 AI 创作，无需在公开环境中录入个人 API Key。

## 推荐：使用 CLI 与外部 Agent 体验

除了在 Web 端浏览与预览外，推荐通过官方 `wp` CLI 或配合外部桌面 Agent（如 Cursor、Claude Desktop、Codex 等）直接连接公开 Demo 环境，复用你本地的 Agent 与模型完成页面生成、编辑、资产查询和截图复核。完整安装与命令说明见 [命令行与外部 Agent 创作 (CLI)](./workflows/cli-agent.md)。

- Demo Endpoint：`https://wp-demo.inputloom.com`
- Demo 体验访问令牌（PAT）：`wp_pat_17990ef5801756ed.c170525c2b4cdfae37ba5cff729484ed37020bc74676f3497c362f3c3ee860f0`

### 方式一：复制提示词给外部 Agent

可直接复制以下提示词发送给桌面 Agent，一站式完成 CLI 安装、登录、Skill 配置与环境自检：

```text
请帮我配置 Web Presentation 的官方命令行工具与配套智能体技能。请按以下步骤执行：

1. 检查当前本地环境是否有 Python 3.11+，并检查 `wp` 命令是否已安装。未安装时优先运行：
   uv tool install web-presentation-cli
   （若当前环境未安装 uv，可使用 pipx install web-presentation-cli）
   安装完成后运行 `wp --version` 验证。

2. 连接并登录 Web Presentation 平台：
   wp login --endpoint https://wp-demo.inputloom.com --token wp_pat_17990ef5801756ed.c170525c2b4cdfae37ba5cff729484ed37020bc74676f3497c362f3c3ee860f0

3. 安装官方智能体技能（web-presentation Skill，由 CLI 引导安装位置）：
   wp skill install
   安装完成后运行 `wp skill status` 验证安装状态。

4. 运行环境自检：
   wp doctor
   并运行 `wp workspace list` 确认当前工作空间已成功接入。

配置完成后请告诉我环境就绪状态，后续幻灯片页面创作我将通过 $web-presentation 技能与你协作。
```

### 方式二：命令行直接使用

若尚未安装 `wp` CLI，可先使用 `uv` 安装：

```bash
uv tool install web-presentation-cli
```

安装完成后，登录 Demo 环境并验证身份、连通性与可用工作空间：

```bash
# 登录公开 Demo 环境
wp login --endpoint https://wp-demo.inputloom.com --token wp_pat_17990ef5801756ed.c170525c2b4cdfae37ba5cff729484ed37020bc74676f3497c362f3c3ee860f0

# 验证当前身份与连通性
wp whoami
wp doctor

# 查看并切换可用工作空间
wp workspace list
```

如需配合桌面 Agent 自动创作，可按需运行 `wp skill install` 安装官方 `web-presentation` Skill。

### Demo PAT 使用注意

- 该 PAT 仅用于公开 Demo 环境体验，多人共用且可能定期轮换或失效。
- 不要通过 Demo 环境上传或生成敏感业务资料。
- 接入自建或正式环境时，请在右上角用户菜单进入 **设置与管理 → 个人设置 → 访问令牌** 创建独立令牌，勿将正式令牌写入文档或仓库；如需切换其他环境，可通过 `wp profile` 或重新 `wp login` 切换。

## Web 端浏览与预览体验

1. 打开 Demo 地址并使用上方账号登录，浏览已有工作空间中的项目、页面、资源、组件、主题和样式。
2. 打开已有项目或新建测试项目，查看代码编辑区、实时预览、截图预览与页面配置。
3. 通过 CLI 与外部 Agent 创建或更新页面后，可在 Web 端即时查看渲染效果、调整配置或进行全屏演示与导出。

更多操作说明见 [用户快速上手](./getting-started.md)、[命令行与外部 Agent 创作 (CLI)](./workflows/cli-agent.md) 与 [AI 协作创作指南](./ai/README.md)。

## 可选：在 Web 端配置内置 AI 助手

Demo 环境不预置在线模型额度。如需在 Web 端使用内置 AI 侧边栏，可自行配置个人模型：

- 点击右上角用户菜单进入 **设置与管理**，在左侧 **个人设置 → 模型连接** 中添加模型供应商连接并选择模型（如需调整提示词、代码规范或工具配置，也可在同一侧边栏对应菜单中修改）。

平台会对保存的 API Key 做加密存储，但 Demo 账号可能被多人共用；如确需在 Demo 中配置，请仅使用低额度、低权限的临时 API Key，切勿使用生产密钥，并在体验结束后及时删除对应配置或吊销密钥。
