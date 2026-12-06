# 进行中的专题工作

本目录集中维护尚有实施、验收或发布收尾事项的计划与工作包。开发者日常接入和现行字段应先读[开发文档入口](../README.md)及对应契约；这里的阶段记录不替代代码、OpenAPI 或稳定指南。

| 专题 | 当前接续事项 |
| :--- | :--- |
| [AI 模型调用架构简化](./ai-model-calling-architecture-plan.md) | 阶段一至阶段三已实施并完成门禁验证（原生 Model/Provider、Responses、Anthropic Messages、端点模式与 SDK 2.78 事件/历史语义收口），后续按需归档 |
| [Demo 项目预览冷启动优化](./preview-cold-start-plan.md) | 待实施。首轮按需加载 YAML 和导出服务，以冷缓存复测决定后续样式裁剪和预览壳预打包 |
| [Windows 本机服务 Skill](./windows-local-skill-plan.md) | 待实施。拟设独立发行仓，记录三仓分工、人日、候选 ZIP 的 Windows 干净机与 Agent 宿主验收 |
| [音频播放联调](./audio/README.md) | 已默认开放；继续记录未覆盖的浏览器、格式和播放生命周期场景，MCP 不在本轮交付范围 |
| [文件鉴权与缓存](./file-storage-auth-cache-plan.md) | 生产存储、真实 S3 和多副本发布验收 |
| [三维资源与渲染](./threejs-resource-implementation-plan.md) | 后续 glTF 阶段与发布环境证据 |
| [Editor UI 设计系统](./editor-ui-design-system.md) | 按阶段推进组件与页面迁移；现行强制规范以根目录 `DESIGN.md` 为准 |
| [CLI OAuth](./cli-oauth-implementation-plan.md) | 主仓授权方案待实施；CLI 客户端在独立仓规划 |
| [CLI 页面版本管理](./cli-page-version-management-plan.md) | 查询与导出、版本比较、重点快照和历史预览已实施；契约、并发边界与真实流程证据见计划第 9 节 |
| [PPTX 导出升级](./pptx-export-upgrade-plan.md) | 各阶段退出条件与产物验收 |
| [页面截图真实页码与路由目录身份收敛](./page-screenshot-page-number-plan.md) | WP1–WP4 已落地（第 8 节门禁，含真实截图链）；三件套已随 `v0.4.6` 同批发布并完成腾讯云实例升级，生产库重截待执行 |
| [资源删除与引用校验优化](./asset-deletion-validation-plan.md) | 待实施。首批（WP1–WP4）统一引用校验、补齐漏检与归档保护、修复死锁、升级协议与性能优化；第二批（WP5）放宽历史版本与有效预览释放待规则确认 |

专题完成后，将稳定契约和操作说明留在相应开发文档，将计划、工作包及验收记录移到[开发过程归档](../../archive/developer-work-2026-10/README.md)，并修复仓内链接。

CLI 字体与主题功能实施和实测已[归档](../../archive/developer-work-2026-10/cli-font-theme/implementation-plan.md)；发布安装包对账在[发布检查清单](../../deployment/release-checklist.md)跟踪。

页内动画与播放收敛的未合入工作继续由 `feature/motion` 分支跟踪；当前 `dev` 目录不复制该分支的过程文件。待功能合入时，仅把稳定契约和开发入口带入现行文档。
