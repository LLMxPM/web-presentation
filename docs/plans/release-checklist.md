<!-- 文件功能：规定发布检查与尚未闭环的验证事项，不包含单次开发者实机调试记录。 -->
# 发布检查与待验证事项

## 飞牛应用中心

- 对照[飞牛复核清单](../../deploy/fnos/README.md#上架前复核)检查本版本的更新说明、真实截图、第三方许可和隐私政策。确认主体、联系方式、数据保留及第三方处理说明与实际运营一致。核查历史公开附件，避免将手动安装作为公开分发渠道。
- 用最终签名包在声明支持的 x86 和 ARM 设备上验证全新安装、保留数据重装、升级、卸载、桌面跳转和预览隔离。复查升级后端口重建、IPv6 不可直连、IPv4 来源限制和内部服务回环监听。测试断网、模型不可用、存储不足时的提示和恢复。

## 工作空间协作

[用户操作](../user/workflows/team-and-workspace.md)和[成员接口契约](../developer/reference/api-contracts.md#成员管理)记录了协作能力的实现范围和待验场景。试用开关 `WORKSPACE_COLLABORATION_ENABLED` 默认关闭，作用于整个实例。先用隔离实例和示例账号验证，避免用含私人源码的工作空间试用。

- 升级前备份业务库、私有文件与密钥，核对有效所有者和成员。排空旧任务和旧实例，先迁移至 `20261212_0300` 或后续 head，再启动同版服务。核对每个 Backend 的开关、签名密钥环、预览域隔离与 Runtime 发布身份。多人协作建议保持 `PREVIEW_ORIGIN_ISOLATION_ENABLED=true`，同源执行的协作者代码会共享业务源站权限。
- 在 SQLite、PostgreSQL 验证旧数据升级与备份恢复。用不同账号、独立浏览器会话和 CLI 复核邀请、双端冲突、共享截图、私有内容、退出后重新加入、账号停用与交接。
- 预热两份 Runtime 缓存，在断网和副本切换下计时验证撤权，覆盖预览模块、素材、构建、SSE 与迟到任务。完成性能对比、演练记录和[用户操作指南](../user/workflows/team-and-workspace.md)后再扩大使用范围。
- 收紧授权时先关开关并逐一撤销不应继续存在的成员。关开关不会收回已授权内容。存在多人数据时不能直接回退到仅检查成员资格的旧程序。回退需隔离写流量并使用一致备份，核对期间新增内容和授权变化。

## 其他发布事项

文件鉴权与隔离发布条件：

- 默认保持 `PREVIEW_ORIGIN_ISOLATION_ENABLED=true`，配置独立预览主机名的 DNS / TLS，验证 `/runtime/` 与受保护 `/build-artifacts/`；业务 Cookie 不设置父域 Domain，预览域不加入业务 CORS。受信私有部署可显式关闭隔离使用单 IP，不能将其作为隔离验收证据，详见[配置边界](../deployment/production/env-vars.md#对外访问)。
- 旧字体桶关闭匿名 ACL / policy，保留 Backend 服务身份迁移读取权限；检查历史绝对 public URL，不能通过重新开放旧入口回滚。
- 排空不兼容 Runtime / Renderer 和构建 attempt；新截图使用内容 hash，旧截图 latest 兼容，不宣称历史表已回填。
- [x] OCI S3 兼容服务路径式寻址配置已落地，详见 [OCI S3 兼容服务](#oci-s3-兼容服务)。
- 跨副本、浏览器导出与外部客户端矩阵按各自范围跟踪；采集成本与回源指标后再决定 CDN。
- Editor 私有截图、资源图片、主题 Logo 与字体地址统一对齐实际 API 入口，验证工作台使用 `localhost`、Backend 公开基址使用 `127.0.0.1` 时图片仍能带登录态加载；External API 的绝对文件地址保持原契约。

---

## 1. Renderer / Runtime 镜像拉取验证

**状态**：检查脚本 `scripts/contracts/check-compose-images.py` 与 npm script `test:contracts:compose-images` 已就绪；发布前需核对 Docker Hub 与 ACR 镜像摘要一致。

**下一步**：从可直连 Docker Hub Registry 的 CI 或主机执行匿名 `docker manifest inspect` 与 `docker pull`，同时核对 ACR digest；将结果留在发布流水线。

---

## 2. 镜像可拉取性定时 CI

**状态**：检查脚本就绪，定时 CI 未接入。

`check-compose-images.py` 可独立运行检查 compose 模板引用的所有镜像是否可拉取，但尚未接入 GitHub Actions 定时触发。

**下一步**：将 `test:contracts:compose-images` 接入 GitHub Actions 定时运行（建议每周）。

**原始记录**：归档计划 GAT2。

---

## 3. Lite 合并浏览器后的容量实测

**状态**：口径对齐完成，实测数据待采集。

开发与用户文档已严格对齐为「5–10 人小团队、预览并发约 3，容量验收前为目标规模非 SLA 承诺」。4 长期进程合并故障域与风险接受决策记录在 [Lite 规模与隔离决策](../deployment/lite/README.md#适用规模与故障域)。

**下一步**：实测单容器 4 进程在 2C4G 下的 RSS 峰值与 P95 基线，验证或修订推荐规模。不达标时修改实现或修订文档，不改阈值宣布通过。

**原始记录**：归档计划 M03′。

---

## 4. arm64 实际构建时长、体积和启动证据

**状态**：设计对齐完成，未进行 QEMU 实际构建。

Lite Dockerfile 采用双 venv 独立依赖隔离（D-Dep3），生产流水线通过 Buildx + `cache-scope` 缓存浏览器层与 uv 层。Lite 压缩体积实测 675 MB（amd64），未触发 800 MiB 复审。

**下一步**：在 Release CI 中完成 arm64 构建，记录层体积分解与实际构建时长。若 Release 超时，先用缓存机制解决；仍不达标则重开 D-Dep3 决策（改单 venv + 改写依赖层承诺）。

**原始记录**：归档计划 B4 arm64，风险 R-Dep5。

---

## 5. M1 自动放映能力与 Runtime 配套

**状态**：源码能力已开放并收敛为 schema 4（2026-10-31），同版部署验证待执行。

2026-11-01 补充：升级到 `20261101_0100` 会强制迁移项目和路由放映配置，旧媒体/时间轴模式改为手动、清理旧字段，现行配置和路由继承保留。部署验证需覆盖带旧配置的数据库升级和项目列表读取；旧 artifact/构建快照仍需重新生成，完整规则见[放映契约](../developer/runtime/slideshow-contract.md#api-与版本)。

Backend `capabilities.slideshow` 声明 `schema_version=4`、`advance_modes` 为 `manual`/`timer`/`scene_end`、`single_window_auto_play` 与 `presenter_auto_play` 为 true、`capture_auto_play` 为 false；`/api/system/scene-capabilities` 另行声明任务角色与独立静态呈现。能力布尔值只表示开发支持，真实浏览器与产物结论由 C3 回填。该声明只对应包含 Scene/Deck 与 Presenter v5 的 Runtime。

**发布要求**：

- Backend 与 Runtime 使用同版部署；不得把声明 schema 4 能力的 Backend 与旧 Runtime 执行池组合后对外宣布支持。平台内部服务不保证混版运行，升级时排空旧服务再切换同版服务。
- 已打开的放映窗口保持创建时的不可变快照；回滚应用不重写历史 artifact。旧 schema 3 及更早配置读取时返回稳定 409，需要按当前版本重建，不保证旧版本可以完整编辑新配置。
- 部署后执行真实浏览器三种翻页模式、保持/释放、循环和 CLI 读改写抽查；不存在暂停或定位入口。MCP 不在当前交付范围。

**下一步**：在目标部署拓扑执行同版升级与回滚演练，并记录版本矩阵和实际证据。

---

## 6. CLI 字体与主题发布包对账

**状态**：发布安装包须按拟发布提交重新构建并核对版本与摘要。

**下一步**：固定两仓提交、CLI/Skill 版本与 OpenAPI 摘要；从最终提交重建安装包，核对包内容和摘要，不复用早期源码快照的包。

---

## 7. 页内动画收敛与集中实机验收

**状态**：旧时间轴实现（`core/motion`、`usePageTimeline.v1`、`Asset*.v2`、Presenter v4 与 `media_end`/`timeline_end`/`auto_start`）已从源码、manifest、E2E 与文档清零；统一使用 `usePageScene.v1` 与独立静态呈现。

指定时刻状态重建与截图已永久放弃；混版矩阵作废。默认 PNG、诊断附图、缩略图和静态导出保留，改用独立静态态。MCP 不列入本轮交付。

**发布要求**：

- 涉及渲染、捕获、构建或放映链路变更时，覆盖内置助手/Editor/CLI 联合创作、真实 Renderer、静态跨产物一致性、媒体发声与播放许可、多窗口、WebGL、受保护媒体缓冲、取消清理、生产裁剪镜像三角色、独立 ZIP 和受控长稳。执行入口为 `tests/e2e/specs/smoke/scene-*.spec.ts`、`protected-media.spec.ts` 与 `tests/e2e/specs/runtime-heavy/scene-joint.spec.ts`。
- 最终候选源码、Backend/Runtime/Renderer 与 CLI 的契约和能力一致；失败回修后重验受影响场景并重新确认镜像/产物身份。
- 回填用户文档与支持矩阵；Firefox/WebKit、移动端、多屏授权及其它未验证环境不作支持承诺。

**下一步**：后续改动触及 Renderer 取消/超时/迟到 PNG、镜像发布或 ZIP 导出时，按需单独补验对应专项。

---

## OCI S3 兼容服务

使用 OCI S3 兼容端点对接私有桶时，必须通过 `AWS_CONFIG_FILE` 配置路径式寻址（`addressing_style = path`）并使用 `signature_version = s3v4`，避免签名不匹配。具体配置步骤见[部署配置](../deployment/production/README.md#oci-object-storage-路径式寻址)。发布前应针对目标私有桶验证签名读写、列举、删除、匿名拒绝、Range / 条件请求、预览、Renderer PNG 与独立 ZIP 导出。

---

## 使用说明

- 已归档专题的待跟进功能验证与候选项统一在[待验证清单](./pending-verification.md)跟踪；本文件聚焦生产部署、镜像、CI 与拓扑运维检查。
- 事项闭环后在对应段落注明完成结论，不要写入私有服务器信息、临时桶名、本机路径或单次调试回执。
- 新增待验证事项按相同格式追加，不混入已闭环条目。
