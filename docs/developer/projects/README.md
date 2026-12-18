# 进行中的专题工作

本目录集中维护尚未开始或尚有实施工作的专题计划，以及跨专题的待验证事项跟踪。开发者日常接入和现行字段应先读[开发文档入口](../README.md)及对应契约；这里的阶段记录不替代代码、OpenAPI 或稳定指南。

## 待验证与后续跟进

- **[待验证与后续跟进清单](./pending-verification.md)**：集中跟踪已归档开发专题中提取的功能验证、真机/跨浏览器/目标应用验收、性能复测、可选补测及后续候选范围（部署与发布运维事项见[发布检查清单](../../deployment/release-checklist.md)）。

## 进行中 / 待实施专题

| 专题 | 当前接续事项 |
| :--- | :--- |
| [平台备份下载与可视化恢复](./backup-download-and-restore.md) | P0～P3 已实现，待接续 PostgreSQL 可视化恢复和独立维护入口 |
| [工作空间跨用户协作](./workspace-collaboration/README.md) | P0–P5 已实现，新增授权默认关闭。[实施记录](./workspace-collaboration/progress.md)与 P6 发布验证待办 |
| [Windows 本机服务 Skill](./windows-local-skill-plan.md) | 待实施。拟设独立发行仓，记录三仓分工、人日、候选 ZIP 的 Windows 干净机与 Agent 宿主验收 |
| [Editor UI 设计系统](./editor-ui-design-system.md) | 按阶段推进组件与页面迁移；现行强制规范以根目录 `DESIGN.md` 为准 |
| [CLI OAuth](./cli-oauth-implementation-plan.md) | 主仓授权方案待实施；CLI 客户端在独立仓规划 |

## 归档机制

专题完成后，将稳定契约和操作说明留在相应开发文档，未闭环验证项迁入[待验证清单](./pending-verification.md)或[发布检查清单](../../deployment/release-checklist.md)，计划、工作包及验收记录移到归档目录并修复仓内链接：

- [2026-12 开发专题归档](../../archive/developer-work-2026-12/README.md)：部署与实机验收、AI 模型调用架构简化、资源删除校验优化、CLI 页面版本管理、预览冷启动优化、页面截图页码收敛、PPTX 导出升级、文件鉴权缓存、三维资源渲染、音频后续验收，以及原 `motion` 与 `playback-redesign` 过程文档。
- [2026-10 开发专题归档](../../archive/developer-work-2026-10/README.md)：放映实施、音频首期实施、CLI 字体与主题实施、远程渲染与旧版预览设计。

发布安装包对账等部署收尾项在[发布检查清单](../../deployment/release-checklist.md)跟踪。
