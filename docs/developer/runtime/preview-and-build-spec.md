# 预览源站、artifact 与构建产物规格

---

## 预览源站与 artifact 接入

本文记录当前 Backend、Runtime、Editor 和 Renderer 共用的预览入口。

### 入口与身份

1. Editor 通过 Backend 创建短期 preview artifact；Backend 在创建时校验用户和工作空间权限，并签发绑定 artifact 的短期预览票据 P。
2. 浏览器打开 Backend 的 `/preview/artifacts/{artifact_id}?token=...`。该入口验签、核对 artifact 并绑定 Runtime 构建版本，返回可信桥接宿主页；默认用户页面 HTML 在 `RUNTIME_PUBLIC_BASE_URL` 指定的**独立主机名**内执行。
3. Runtime 的 `/__preview` 消费已绑定版本的 P。Renderer 浏览器也使用本次 attempt 的 P；受控初始文档请求可使用预览请求头。Runtime 和构建 Worker 回源 Backend 内部接口时使用服务票据 S。P 与 S 不得混用。
4. 浏览器读取预览素材使用 artifact 范围的 P。Backend 在处理缓存、`304`、`HEAD`、`Range` 之前校验身份、artifact、资源版本；用户业务 Cookie 保持 host-only，预览域不得加入业务 CORS。

成员预览票据通过 `workspace_grant` 绑定发起人的授权版本。Backend 在换票、读取受保护内容和续签时复核授权，续签和释放还需校验操作者。Runtime 以原票据摘要区分缓存，成员授权从换票请求发起时计算最长 30 秒，超过期限需要重新验证。服务任务使用独立授权。双副本断网下的实际撤权时间见[待验证清单](../../plans/release-checklist.md#工作空间协作)。

预览票据是短期持有式授权，不能描述为“只有原登录用户可访问”。Editor 的续签重新检查当前权限；artifact 过期或运行态清空后需要创建新预览，不能把旧 artifact 指向新内容。

`PREVIEW_ORIGIN_ISOLATION_ENABLED` 默认 `true`；受信私有部署可显式设为 `false`，使预览和私有构建使用配置的同主机名地址，不再改写回环地址。此时用户代码共享业务源站权限；票据、文件鉴权、版本绑定和消息来源检查继续生效。部署步骤见[单 IP 访问](../../deployment/lite/README.md#局域网单-ip-访问无域名)，公开服务保留默认隔离。

### artifact 与运行时

- preview artifact 固化入口、配置、模块与资源映射，临时保存在运行态存储；具体数据与失效语义见[Backend 预览 artifact](../backend/preview-artifacts.md)。
- 页面、工作空间组件和 previewSchema 的 import 边界以 [Runtime Kit 契约](./runtime-kit.md)与 Backend 校验为准。
- Runtime 以内部服务身份读取 manifest、配置和模块，浏览器加载编译后的页面；构建使用独立的 build snapshot，不复用预览票据。
- Editor 与可信宿主页、Runtime 的消息须核对窗口、精确 origin、协议版本和 artifact。预览版本与错误处理见[预览构建链路](../architecture/preview-and-build-flow.md)。

修改此链路时，同时检查 [`preview.py`](../../../backend/app/api/routes/preview.py)、[`internal_runtime.py`](../../../backend/app/api/routes/internal_runtime.py)、[`runtime-saas-preview.ts`](../../../runtime/src/core/plugins/runtime-saas-preview.ts)和部署网关规则。生产 S3、多副本及发布待验收项以[发布检查清单](../../plans/release-checklist.md)为准。

---

## 构建产物规格

构建产物是 Runtime 基于 Backend build snapshot 生成并回传的静态文件集合。

### 产物来源

Backend 创建构建任务和 build snapshot，Runtime 拉取 snapshot 后生成临时入口并执行 Vite 构建。构建完成后，Runtime 将产物压缩并上传回 Backend。

### Backend 职责

- 保存构建任务状态。
- 保存或托管构建产物。
- 提供稳定下载或静态访问地址。
- 记录失败原因和必要诊断信息。

### Runtime 职责

- 基于 snapshot 构建，不读取漂移状态。
- 输出可由 Backend 托管的静态产物。
- 回传构建日志摘要和失败信息。

### 契约测试

构建产物结构变化时，应更新 `tests/contracts/runtime-backend/release-artifact-spec.test.ts` 和 Runtime 自身集成文档。
