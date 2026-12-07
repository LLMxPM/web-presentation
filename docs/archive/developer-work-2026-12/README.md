# 开发专题过程归档（2026-12）

本目录保存 2026 年 11–12 月收口并归档的开发专题计划、工作包、实施记录与验收基线（包含已完成专题，以及代码主体已落地、剩余待验证或可选补测事项已迁出的专题）。归档反映当时的分支、提交和结论；当前行为以[开发文档](../../developer/README.md)、实际代码与契约为准。未闭环的功能验证、真机/跨端验收及发布运维项统一在[待验证清单](../../developer/projects/pending-verification.md)和[发布检查清单](../../deployment/release-checklist.md)跟踪。

| 归档 | 原位置与状态 | 内容 |
| :--- | :--- | :--- |
| [部署与实机验收](./remote-acceptance-test-plan.md) | 已闭环（2026-12-07） | OCI 大阪第二台真实 S3 与 ARM64 验收，附腾讯云截图、本机门禁、Lite 和 CLI 的同期证据 |
| [AI 模型调用架构简化](./ai-model-calling-architecture-plan.md) | 已闭环（2026-12-05） | 阶段 1–3 原生 Model/Provider、Responses、Anthropic Messages 与 SDK 2.78 收口规划 |
| [资源删除与引用校验优化](./asset-deletion-validation-plan.md) | 已闭环（2026-12-06） | WP1–WP4 与 WP5 统一引用校验、外键死锁修复、Alembic 索引回填与历史版本释放 |
| [CLI 页面版本管理](./cli-page-version-management-plan.md) | 已实施并收尾，历史预览与快照并发已补证 | 主仓 External API 与 CLI 版本查询/导出/比较/快照/历史预览规划；可选补测见[待验证清单](../../developer/projects/pending-verification.md#8-cli-页面版本管理可选补测) |
| [Demo 项目预览冷启动优化](./preview-cold-start-plan.md) | 阶段 0–3 已合入（公网复测已迁出） | 按需加载 YAML/导出与预打包生产预览壳规划；公网复测见[待验证清单](../../developer/projects/pending-verification.md#1-demo-项目预览冷启动优化) |
| [页面截图真实页码与路由目录身份收敛](./page-screenshot-page-number-plan.md) | WP1–WP4 已发布，腾讯云补图通过 | Runtime 单点解析页码与路由目录出截图身份；专题余项见[待验证清单](../../developer/projects/pending-verification.md#2-页面截图真实页码与路由目录身份收敛) |
| [PPTX 导出升级](./pptx-export-upgrade-plan.md) | S0–S5 已落地（目标应用验收已迁出） | 导出任务隔离、iframe 采集、排版映射与多轮复核；未闭环验收见[待验证清单](../../developer/projects/pending-verification.md#4-pptx-导出升级) |
| [文件存储鉴权与缓存](./file-storage-auth-cache-plan.md) | W01–W11 代码主体已落地，OCI 私有桶验收通过 | 私有文件鉴权、票据分工与缓存加固规划；专题余项见[待验证清单](../../developer/projects/pending-verification.md#3-文件存储鉴权与缓存) |
| [三维资源复用与渲染](./threejs-resource-implementation-plan.md) | M1（W01–W10）已交付（基线与 M2/M3 候选已迁出） | GLB 校验、复用、`AssetModel.v1` 与静态帧；遗留记录见[待验证清单](../../developer/projects/pending-verification.md#5-三维资源与渲染) |
| [音频后续验收与增强](./audio/README.md) | 默认开放（多端补证与增强候选已迁出） | [原验收清单](./audio/acceptance.md)与 E01/E02/E03b 候选；未覆盖格式/浏览器见[待验证清单](../../developer/projects/pending-verification.md#6-音频播放与多端覆盖) |
| [页内动画首期规划（已废弃基线）](./motion/README.md) | 已被收敛替换，保留历史选型与证据 | `usePageTimeline.v1` 时代 G0/G1 证据与 WP01–WP12（已由 `playback-redesign` 整体替代） |
| [放映动画能力收敛](./playback-redesign-proposal.md) | A1–C3 已完成、GC 已关闭（2026-11-01） | [工作包清单](./playback-redesign/work-packages/README.md)、[开发记录](./playback-redesign/development-record.md)与[推迟候选 D1–D3](./playback-redesign/work-packages/deferred-candidates.md)；C3 沿用项及推迟索引见[待验证清单](../../developer/projects/pending-verification.md#7-页内编排与放映收敛c3-沿用项未支持边界与推迟候选) |

归档不等于所有发布环境、浏览器组合或外部目标应用均已验收。阅读历史结论时，应结合[待验证清单](../../developer/projects/pending-verification.md)和[发布检查清单](../../deployment/release-checklist.md)核对当前未闭环事项。
