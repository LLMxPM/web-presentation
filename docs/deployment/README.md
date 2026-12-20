<!-- 文件功能：部署方式选择入口，引导读者按场景选择 Lite 或生产部署，并导航到子目录专题文档。 -->
# 部署指南

`web-presentation` 提供两种部署方式，按团队规模和基础设施选择。

| 方式 | 适用场景 | 基础设施 |
| :--- | :--- | :--- |
| **Lite 轻量版** | 个人创作者、5–10 人小团队、NAS 自托管 | 单容器（SQLite + memory runtime + 内置 Chromium），零配置启动 |
| **生产版** | 正式上线、多人协作、高可用需求 | 多容器（PostgreSQL + Redis + 独立 Renderer），分角色拓扑 |

## Lite 轻量版

| 文档 | 内容 |
| :--- | :--- |
| [快速部署总览](./lite/README.md) | 架构说明、极简启动、适用规模与故障域 |
| [Docker 命令行](./lite/docker.md) | `docker run` 和 Compose 部署 |
| [飞牛 fnOS](./lite/fnos.md) | 应用中心安装包与 Docker 管理器手动部署 |
| [群晖 DSM](./lite/synology.md) | 群晖 Container Manager 部署 |
| [日常维护](./lite/maintenance.md) | 无损升级、备份还原与反代配置 |

## 生产版

| 文档 | 内容 |
| :--- | :--- |
| [生产部署指南](./production/README.md) | 模板选型、最小配置、公网 URL、启动验证与排障入口 |
| [Compose 部署说明](./production/compose.md) | 三个模板差异、副本扩容与滚动发布 |
| [部署环境变量](./production/env-vars.md) | 核心变量分组与关键约束 |
| [多 Backend 一致性](./production/multi-backend.md) | 共享密钥、密钥轮换与 AI Run 停机语义 |
| [版本兼容与升级窗口](./production/compatibility-matrix.md) | 历史固定组合、同版升级与摘流策略；不保证内部服务混版 |
| [执行隔离与权限](./production/execution-isolation.md) | 构建领取器、编译子进程边界与权限矩阵 |
| [CI/CD 与容器发布](./production/cicd.md) | 镜像构建、发布策略和 GitHub Actions |

## 运维操作

| 文档 | 内容 |
| :--- | :--- |
| [运维操作总览](./operations/README.md) | 按部署形态与场景快速分流 |
| [应用备份、下载与恢复](./operations/application-backup.md) | 单进程可视化备份、独立加密包导出与 Lite 恢复切换 |
| [备份与恢复](./operations/backup-restore.md) | 数据库、资源、构建产物和密钥的全清单手动备份 |
| [升级与回滚](./operations/upgrade-rollback.md) | 镜像升级、数据库迁移和回滚 |
| [部署排障](./operations/troubleshooting.md) | 健康检查、Runtime、AI 设置和迁移问题 |

仓库根 `deploy/` 承载实际 Compose 模板、Dockerfile 和部署脚本；本目录承载使用说明和运维指南。内部发布检查清单维护在仓库 `docs/plans/release-checklist.md`。
