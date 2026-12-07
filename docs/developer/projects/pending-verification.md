# 待验证与后续跟进清单

本清单集中跟踪从已归档开发专题中提取的**功能验证、真机/跨浏览器/目标应用验收、性能复测、可选补测及后续候选范围**。部署形态、镜像拉取、CI 门禁、容器容量与同版升级运维事项继续在[发布检查清单](../../deployment/release-checklist.md)跟踪，不重复登记。

2026-12-07 部署与实机验收已收口。大阪第二台真实 S3、腾讯云补图及同期复验结果见[部署与实机验收归档](../../archive/developer-work-2026-12/remote-acceptance-test-plan.md)。移出该轮验收的事项随原专题留存。

> 凡已完成对应验证或明确放弃的项目，请在本清单勾选并注明日期与证据位置，再按需清理或转入稳定文档。

---

## 1. Demo 项目预览冷启动优化

归档来源：[Demo 项目预览冷启动优化规划](../../archive/developer-work-2026-12/preview-cold-start-plan.md)（阶段 0–3 代码与双 Dockerfile 预打包预览壳已合入）。

- [ ] **OCI Demo 上线公网冷启动复测**：在部署新版 Demo 后，使用[冷启动探针](../../../scripts/testing/preview-cold-start-probe.mjs)对 `/welcome` 执行 5 轮对照采样，记录耗时、JS/CSS 请求数、编码后正文字节及 150 秒窗口完成率，与 2026-12-01 基线对比；同时补充首次打开导出弹窗与三种导出服务的交互等待耗时记录。

---

## 2. 页面截图真实页码与路由目录身份收敛

归档来源：[页面截图真实页码与路由目录身份收敛规划](../../archive/developer-work-2026-12/page-screenshot-page-number-plan.md)（WP1–WP4 已随 `v0.4.6` 发布，腾讯云 Demo 实例已升级）。

- [x] **腾讯云 Demo 实例批量重截**。2026-12-07 逐项目补齐 93 页，复查 Demo 账号可见的 105 页均有最新截图，抽查两个项目的首末路由缩略图正常加载。[验收记录](../../archive/developer-work-2026-12/remote-acceptance-test-plan.md#同期验证记录)
- [ ] **飞牛实例升级与重截**：将飞牛实例升级到 `v0.4.6+` 同批版本并完成存量页面重截与诊断复核。
- [ ] **模板写入路径防漂移断言（低优）**：在测试中为 `project_template_package_service.py` 写入 `component` 路径的 `@/views/<code>.<ext>` 形态补充与 `project_route_service.py` 同级的回归断言（R6）。

---

## 3. 文件存储鉴权与缓存

归档来源：[用户文件存储鉴权与缓存实施规划](../../archive/developer-work-2026-12/file-storage-auth-cache-plan.md)（W01–W11 代码主体已落地，与[发布检查清单](../../deployment/release-checklist.md)联动）。

- [x] **OCI S3 私有桶交付验收**。2026-12-07 大阪第二台通过签名与匿名隔离、素材响应头与 Range、预览、截图及 ZIP 构建。[验收结果](../../archive/developer-work-2026-12/remote-acceptance-test-plan.md#2026-12-07-验收结果)
- [ ] **生产旧字体桶迁移读取与字体跨域**。关闭旧桶匿名 ACL / policy 后，验证按需迁移读取与字体跨域。
- [ ] **生产预览域与多副本验收**：验证生产独立预览域 DNS / TLS、`PREVIEW_ORIGIN_ISOLATION_ENABLED=true` 下 host-only Cookie 隔离与跨副本热缓存鉴权矩阵。
- [ ] **全场景可视化与导出矩阵（local + S3）**：覆盖单页、整项目、组件、资源、历史、模板预览（图片/字体/图表）、Renderer 无登录态截图、含私有素材构建与浏览器导出的完整矩阵。
- [ ] **对象缓存与成本基线补全**：将 S3 冷回源改为有界流式下载，补齐超大文件准入、容量限制与观测指标（W09）；发布后采集一个完整计费周期的出网字节与回源指标（W12），再决定 CDN 或签名直连增量。
- [ ] **独立截图历史元数据目录与引用清理规则**：明确历史截图元数据与引用清理策略（当前未回填历史表，旧指针暂按 `latest` 兼容）。

---

## 4. PPTX 导出升级

归档来源：[Runtime PPTX 导出升级规划](../../archive/developer-work-2026-12/pptx-export-upgrade-plan.md)（S0–S5 实现与多轮复核修复已落地）。

- [ ] **PowerPoint / WPS 实机视觉与编辑验收**：在固定版本的 PowerPoint 与 WPS 中打开真实导出产物，验证排版、列表回车续编、卡片整组移动与拆组、原生柱状/折线/饼/环图数据编辑、主题切换与母版编辑，并确认保存重开后无修复提示。
- [ ] **真实项目取消与共享链路 E2E**：覆盖真实项目下载链路各取消时点（准备中、fetch 中、转换中、打包中）的零下载与互斥锁释放验收，并补跑共享 PDF 与截图链路回归。
- [ ] **固定样本性能基准采集**：在固定样本（1/10/30 页，纯文本、重复资源、图片/截图/渐变密集）采集冷/热缓存各阶段耗时、长任务、峰值内存与产物大小基线。
- [ ] **后续增强候选（需时再立项）**：OOXML 后处理移入 Worker（避免主线程同步解压/重压）、完整跨层叠上下文模型（S2 遗留）、导出报告按页/级别/原因筛选与诊断 JSON 下载 UI（S3 遗留）。

---

## 5. 三维资源与渲染

归档来源：[三维资源复用与渲染实施计划](../../archive/developer-work-2026-12/threejs-resource-implementation-plan.md)（M1 单文件 GLB W01–W10 已完成）。

- [ ] **M1 首帧时间与峰值内存基线补采**：W00 阶段未单独留存首帧时间与峰值内存实测记录，需在固定样本下补采基线数据。
- [ ] **后续功能候选（未启动）**：M2 多文件 glTF/bin/纹理文件集（原 W11–W13）与 M3（骨骼动画片段扩展、Draco/KTX2/Meshopt、持久化缩略图、编辑态保存视角）。

---

## 6. 音频播放与多端覆盖

归档来源：[音频后续验收与增强](../../archive/developer-work-2026-12/audio/README.md)与[音频联调与验收计划](../../archive/developer-work-2026-12/audio/acceptance.md)（Chromium 下的 WAV/MP3、旁白、cue 长稳已通过并默认开放）。

- [ ] **未覆盖音频格式实机验收**：在真实浏览器验证 M4A/AAC、OGG 格式的上传、试听、Range seek 与播放生命周期（A01–A03、A05）。
- [ ] **未覆盖浏览器矩阵实机验收**：在 Firefox 与 WebKit（Safari）执行音频手动播放、autoplay blocked 恢复、双窗口与 cue 长稳验证（A10、A12、A20）。
- [ ] **后续增强候选（需时独立立项）**：原改造计划 E01（External 资源引用与页面资源依赖）、E02（音频时长与版本元数据）、E03b（External 构建任务创建/查询/等待）。

---

## 7. 页内编排与放映收敛（C3 沿用项、未支持边界与推迟候选）

归档来源：[C3 集中实机验收与交付](../../archive/developer-work-2026-12/playback-redesign/work-packages/c3-acceptance-release.md)、[开发记录](../../archive/developer-work-2026-12/playback-redesign/development-record.md)与[推迟候选](../../archive/developer-work-2026-12/playback-redesign/work-packages/deferred-candidates.md)。

- [ ] **C3 沿用既有验收的 3 项（触及对应链路时须单独重验）**：`compose-images`、Renderer 取消/超时/迟到 PNG 专项、独立构建 ZIP 导出放映（2026-11-01 C3 期间因与 motion 收敛无交集而沿用既有验收）。
- [ ] **30 分钟长稳帧内内存复测**：原 C3 30 分钟长稳 119 样本通过，但 CDP 跨 iframe 堆指标口径作废；后续切至运行时帧内 `performance.memory` 后尚未重跑 30 分钟长稳。
- [ ] **未验证/暂不支持环境矩阵**：真实双屏 `getScreenDetails` 授权（C3 仅在单屏执行）、Firefox / WebKit、移动端、操作系统真实休眠恢复、全屏入口无人值守长稳。
- [ ] **推迟功能候选（D1–D3，不阻塞当前交付）**：D1 动效目录化、D2 高级 Three.js 实例扩展、D3 产品级无人值守放映（各项目启动条件见[推迟候选](../../archive/developer-work-2026-12/playback-redesign/work-packages/deferred-candidates.md)）。

---

## 8. CLI 页面版本管理（可选补测）

归档来源：[CLI 页面版本管理实施规划 §9.4](../../archive/developer-work-2026-12/cli-page-version-management-plan.md#94-重验证范围的收尾结论)（已实施并随 CLI `v0.4.2` 收尾）。

- [x] **历史版本预览真实 Runtime artifact 联调**。2026-12-07 通过 CLI `0.4.2` 请求历史版本，浏览器在真实 Runtime 中显示目标旧版内容。[验收记录](../../archive/developer-work-2026-12/remote-acceptance-test-plan.md#同期验证记录)
- [x] **PostgreSQL 快照标记与新版本保存并发样本**。2026-12-07 两个独立 API 客户端在真实 PostgreSQL 上并发提交，8 轮均保留旧快照的重点标记与新版本的当前状态。[验收记录](../../archive/developer-work-2026-12/remote-acceptance-test-plan.md#同期验证记录)
- [ ] **PostgreSQL 其余版本链并发场景（可选）**。扩大样本时，可在独立 PostgreSQL 上补跑 `backend/tests/integration/test_page_version_concurrency.py` 所列的双快照、双保存及恢复与保存场景。
