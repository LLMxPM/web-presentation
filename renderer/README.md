# Renderer

Renderer 是独立的远程 Chromium 执行服务，负责页面截图、渲染诊断与浏览器生命周期管理，不连接平台数据库。Python 包名为 `wp_renderer`，与 Backend 的 `app` 共存于根 uv workspace。

## 本地运行

从仓库根目录执行：

```powershell
uv sync --all-packages --all-groups --all-extras --locked
uv run --project renderer playwright install chromium
uv run --project renderer uvicorn wp_renderer.main:app --host 127.0.0.1 --port 7400 --no-access-log
```

Linux 首次安装使用 `playwright install --with-deps chromium`。配置按进程环境、`renderer/.env`、根 `.env` 的优先级读取，不受启动目录影响。先执行 `pnpm run env:check` 检查跨服务配置。

Backend 的 `RENDER_WORKERS_CONFIG` 必须包含本服务的 `RENDER_WORKER_ID` 和可达地址。两侧使用相同的 `RENDER_SERVICE_CREDENTIAL` 或凭据文件及 `RENDER_PROFILE_DIGEST`。空值、缺失文件和占位密钥会阻止服务启动。

`/livez` 检查进程存活；`/readyz` 在启动自检后返回事件循环、子进程支持、Chromium 可执行条件与槽位状态。自检会实际启动一次 Chromium 并打开空白页；失败时 `/readyz` 返回 503 和稳定 `reason`（`RENDERER_EVENT_LOOP_UNSUPPORTED` / `RENDERER_BROWSER_UNAVAILABLE`），不会静默降级。`slot_state=busy` 只表示正在执行，不影响健康判定。`RENDER_SELF_CHECK_BROWSER=false` 可跳过浏览器验证，仅用于明确不需要渲染的排查场景。控制 API 还需要服务身份令牌。详细契约见 [远程渲染服务](../docs/developer/backend/remote-render-service.md)。

## 测试与交付

自动放映对捕获上下文、媒体静态帧和导出的配套工作见 [Renderer、渲染契约与导出实施计划](../docs/archive/developer-work-2026-10/slideshow/renderer.md)（待实施）。

```powershell
pnpm run test:renderer
pnpm run test:python-workspace
pnpm run test:render-e2e
docker build -f renderer/Dockerfile -t web-presentation-renderer:local .
python scripts/contracts/check-image-startup.py --image web-presentation-renderer:local --variant renderer
```

`test:renderer` 运行不依赖真实浏览器的单元测试；`test:render-e2e` 准备隔离的 E2E 数据和四个服务，通过 Editor 发起截图，检查任务成功及 PNG 内容、尺寸，依赖 Node 与 Python 两套 Playwright Chromium。

Release **计划**与平台、Runtime 同步发布 `llmxpm/web-presentation-renderer:<release_tag>`；**该承诺尚未经过真实 Release 验证，当前镜像未推送、registry 中不可拉取**。首次推送预计发生在下一次 Release；在首次发布与可拉取性验证完成前，请把「与平台同版本发布」当作计划口径而非既成事实。稳定版本验证通过后再更新 `latest`；部署及回滚时固定同一发布版本的镜像组合。
