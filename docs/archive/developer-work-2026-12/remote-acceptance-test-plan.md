# Web Presentation 部署与实机验收计划

2026-12-07 已收口并归档。最终验收范围为 **OCI 大阪第二台的真实 S3 文件交付**。候选主仓提交为 `d9086cb69532ccfce3824097f841ca61dff2faf1`。大阪第二台沿用已构建的 ARM64 平台、Runtime 和 Renderer 镜像，在独立 Compose 环境中通过验收。现行配置与发布状态见[生产部署说明](../../deployment/production/README.md#oci-object-storage-路径式寻址)和[发布检查清单](../../deployment/release-checklist.md#oci-s3-兼容服务)。

双公网出口冷启动、WPS 等客户端专项、长稳、完整部署升级回滚和飞牛实机升级已移出本轮验收。技术专题余项见[跟进清单](../../developer/projects/pending-verification.md)。

## 环境

- 使用现有 OCI 账号在 `ap-osaka-1` 创建独立私有桶 `wp-s3-acceptance-osaka-20261207`。测试身份仅获得该桶所需权限。
- 大阪第二台的验收 Compose 使用独立 PostgreSQL、Redis、测试资源及回环入口。公网 Demo 继续运行 `v0.4.6`。
- 测试使用 OCI S3 兼容端点。隔离 Backend 的 AWS SDK 配置通过 `AWS_CONFIG_FILE` 指定 `s3.addressing_style = path`。凭据仅注入隔离 Backend，产物回执不记录密钥、会话或预览票据。[OCI S3 兼容接口](https://docs.oracle.com/en-us/iaas/Content/Object/Tasks/s3compatibleapi.htm)

## 验收项

| 检查 | 通过证据 |
| --- | --- |
| 桶和对象权限 | 桶为 `NoPublicAccess`。S3 签名客户端能在指定桶写入、读取、列举和删除测试对象。匿名访问被拒绝。 |
| 私有素材上传与预览 | 用业务接口上传固定测试素材。预览票据可读取同一字节，素材无票据访问返回鉴权错误。核对 `HEAD`、`Range` 和条件读取。 |
| Renderer 截图 | 含私有素材的真实页面生成可下载 PNG，尺寸、页面版本和对象摘要可核对。 |
| 独立构建 | 含同一素材的项目生成可解包 ZIP，归档中保留与上传一致的素材，静态入口能打开。 |

记录桶权限、接口状态、产物尺寸及摘要、测试版本和异常。结束后清理本轮专属容器、卷和网络，留存私有桶和验收回执。

## 2026-12-07 验收结果

大阪第二台隔离验收通过。OCI 签名写入、读取、列举返回 200，删除返回 204，匿名对象请求返回 404。应用的无票据素材请求返回 401，授权请求返回 GET 200、HEAD 200、Range 206 和条件读取 304，读到的字节与上传样本一致。

Chromium 在无业务会话 Cookie 时加载了预览和受保护图片。Renderer 生成 1920 × 1080 PNG，项目生成包含原始素材的 30 条目 ZIP，禁用外网后可直接打开。原始素材、PNG 和 ZIP 分别与 OCI 桶内对象核对 SHA-256。两轮隔离 Compose 均已清理，私有桶和验收产物保留。证据为 `test-results/deployment-validation/20261207-d9086cb/oci-s3-final.json`。

初次探针的 SDK 默认寻址返回 `SignatureDoesNotMatch`。同一凭据改为路径式寻址后返回 200，复验沿用原候选镜像。

验收结束后已撤销客户密钥并删除本轮专属 IAM 策略和临时身份。OCI 控制面复读确认桶仍为 `NoPublicAccess`。

## 同期验证记录

| 项目 | 结果 |
| --- | --- |
| 本机门禁 | 七个非浏览器阶段通过。正式 Playwright 共 41 项通过、1 项跳过，跳过的放映联合用例已在单独的有头 Chromium 中通过。 |
| 腾讯云 Demo 截图 | Demo 账号提交的 93 个补图任务全部成功。复查 13 个项目的 105 个页面均有最新截图，抽查两个项目的首末路由缩略图正常加载。 |
| 大阪 ARM64 候选 | 四类镜像完成原生构建，隔离栈生成 1920 × 1080 PNG 和离线可播放的 ZIP。双执行副本首轮有一张截图失败，原因未确认。同版复跑四张 PNG、四份 ZIP 全部成功，渲染槽位已释放。 |
| 镜像站与 Lite | Docker Hub 四类 `v0.4.6` 镜像匿名拉取成功，amd64 和 arm64 的镜像 manifest 与 ACR 逐一一致。本机 Lite 2 核 4 GB 混合负载下，三客户端的 30 次预览、截图和构建成功。 |
| CLI 页面版本 | CLI `0.4.2` 的历史版本预览在真实 Runtime 中显示目标旧版。真实 PostgreSQL 中，旧快照标记与新版本保存并发提交的 8 轮 API 验证均通过。 |
| PowerPoint | 真实导出的单页 PPTX 在 PowerPoint 16 中可编辑、保存并重开。 |

本批证据目录为 `test-results/deployment-validation/20261207-d9086cb/`。完整记录见 `progress.md`，腾讯云补图见 `tencent-demo-final.json`，CLI 历史预览及并发见 `cli/historical-preview.json`、`cli/page-version-postgres.json`。

