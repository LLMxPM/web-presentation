# 内部规划与验收跟踪

本目录仅维护**尚未实施的规划方案、跨专题待验证事项与发布检查清单**，不随对外文档站发布，也不作为现行实现或接口契约的唯一依据。现行生效规范请先查阅[开发文档入口](../developer/README.md)与[部署指南](../deployment/README.md)。

## 目录内容

| 文档 | 说明 |
| :--- | :--- |
| [待验证与后续跟进清单](./pending-verification.md) | 跨专题的功能验证、真机/跨浏览器验收、性能复测及后续候选范围 |
| [发布检查与待验证事项](./release-checklist.md) | 部署形态、镜像拉取、CI 门禁、容器容量与升级运维发布检查 |
| [CLI OAuth 主仓实施计划](./cli-oauth-implementation-plan.md) | 平台侧 CLI OAuth 授权方案（待实施） |
| [Windows 本机服务 Skill 实施计划](./windows-local-skill-plan.md) | Windows 离线本机服务发行方案（待实施） |

## 维护规则

- 专题实施完成后，将稳定契约与操作说明回写至 `docs/developer/`、`docs/deployment/` 或 `docs/user/`，未闭环验证项迁入本目录清单后清理原规划稿。
- 历史治理决策或已定档记录放入 `docs/archive/`。
- 不要将单次调试回执、临时环境信息或私人路径写入仓库。
