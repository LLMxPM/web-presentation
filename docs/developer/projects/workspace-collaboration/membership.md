# 成员与接口设计

[返回方案](./README.md) · [并发编辑与撤权](./consistency.md) · [实施与验收](./delivery.md)

> 本文记录实施前的方案与验收目标。[交付记录](./progress.md)列出了实际实现、契约与仍待实测的场景。

以下为拟议契约。实现时按 Backend 的路由、Schema、服务、仓储、模型分层落地，OpenAPI 和生成类型同步更新。

## 1. 现状与建议改动

| 已核对位置 | 现状 | 处理 |
| --- | --- | --- |
| [WorkspaceMember](../../../../backend/app/models/workspace.py)、[枚举](../../../../backend/app/models/enums.py) | 已有 `(workspace_id, user_id)` 唯一约束、角色和状态。ORM 和数据库都默认 `owner` | 复用关系表，移除两处所有者默认值，新增记录显式赋角色。保留新建空间、创建者成员、默认主题和样式的一次性初始化 |
| [WorkspaceService](../../../../backend/app/services/workspace_service.py)、[WorkspaceRepository](../../../../backend/app/repositories/workspace_repository.py) | 列表按启用成员过滤，详情只检查未删除和启用成员。更新与删除复用同一检查。`touch` 修改空间公共时间 | 拆分内容、治理、个人操作。列表和详情投影本人角色与最后访问时间，删除保留现有项目阻断 |
| [用户管理](../../../../backend/app/api/routes/users.py)、[登录依赖](../../../../backend/app/api/dependencies.py) | 账号目录限平台管理员，平台角色与空间角色分开 | 保留目录权限，新增最小的定向邀请能力，不放开 `/api/users` |
| [用户指南](../../../user/workflows/team-and-workspace.md) | 将平台管理员描述为能进入所有空间，与上述列表和详情不一致 | 以实际成员检查为准。实施时先勘误，功能验收后再更新邀请教程 |

## 2. 成员生命周期

**关系、邀请和账号各自表达一种状态。** 邀请不产生可用成员资格，禁用账号不删除成员历史，移除不删除其内容。

| 动作 | 条件和原子结果 |
| --- | --- |
| 发邀请 | 所有者输入完整用户名并选择 `member` 或 `viewer`，与登录使用相同的用户名匹配规则。绑定不可变的用户 ID。建议有效期 7 天，同人同空间最多一个有效邀请 |
| 接受 | 只有收件人可接受。重验空间、账号、邀请人仍是所有者、期限、目标和当前成员关系。原子消费邀请并新建或恢复同一成员行，使用本次邀请角色，重置最近访问 |
| 拒绝、撤回、过期 | `pending → declined / revoked / expired`，均为终态。`now >= expires_at` 即无效，发新邀请时先在事务内处理已过期项，无需等待清理任务。重发产生新 ID，旧邀请失效 |
| 改角色 | 仅所有者可在编辑者和只读间调整，立即生效。禁止改自己、用通用 PATCH 设置 `owner` 或改变成员所属空间 |
| 移除、退出 | 所有者移除他人或非所有者退出，关系改为 `archived`，记录原因及本人权限版本变化。再加入需重新接受，不恢复旧任务、旧票据或旧邀请 |
| 主动转让 | 所有者选择同空间已启用编辑者，确认目标用户名与空间。一次事务将原所有者降为编辑者、目标升为所有者，递增双方版本，撤销未处理邀请。原所有者仍可编辑，离职需另行退出或移除 |
| 账号禁用 | 立即停止该账号访问，递增账号授权版本，按现有流程停用登录会话，废止相关待处理邀请。保留关系，重新启用后可按届时有效的角色重新登录，已移除关系不复活 |
| 所有者已停用 | 其他成员保留既有权限，禁止自动升权。建议平台管理员仅可将所有权交接给**已有启用编辑者**，填写原因并记录审计，原所有者关系停用。没有合格编辑者时保留数据，走原账号恢复流程，不自动接管私人空间 |
| 归档、恢复空间 | 归档是对整个团队的操作，撤销待处理邀请并冻结内容访问。归档列表只提供最小空间摘要和本人角色，所有者可恢复、移除成员，其他人可退出。恢复仅恢复当下有效成员的访问，不恢复旧任务 |
| 删除空间 | 仅所有者，保留 `WORKSPACE_HAS_PROJECTS`。建议有其他在册成员或待处理邀请时先返回 `409 WORKSPACE_HAS_COLLABORATORS`，要求先完成交接或清退。显示剩余资产数量和影响，软删除后所有入口不可见 |

用户名定向邀请会让所有者确认特定账号是否可邀请。建议只接受完整匹配，限制每个发起账号及空间的频率，未注册、停用统一返回“该账号不可邀请”，不返回邮箱、平台角色、最后登录时间或匹配列表。若要完全隐藏注册状态，改用收件人主动生成的短时邀请标识，另行评审这一取舍。

## 3. 数据与事务约束

| 位置 | 拟增或调整 | 约束 |
| --- | --- | --- |
| `workspace_members` | `role`、`status` 沿用，增 `revision`、`joined_at`、`last_opened_at` | 角色仅 `owner/member/viewer`，状态仅 `active/archived`。变更角色、退出、移除、重新加入递增 `revision`。访问时间不改变授权版本 |
| `workspaces` | `access_version`、`collaboration_started_at` | 归档、恢复、软删除时递增版本。首次接受时标记协作开始，人员清空也不回退，用于兼容旧写接口。已有多人空间迁移时补标记 |
| `users` | `access_version` | 账号停用与重新启用时递增，避免快速启停后旧任务继续。复用现有账号与登录态体系 |
| `workspace_invitations` | 不透明 ID、空间、邀请人、收件人、角色、状态、创建/到期/处理时间、接受时的成员版本 | `pending/accepted/declined/revoked/expired`。按空间和收件人分别建状态分页索引，待处理项按空间和收件人加部分唯一索引 |
| `workspace_membership_events` | 空间、动作、操作者、目标、前后角色/状态、邀请 ID、时间、原因、请求标识 | 与成功变更同事务追加。仅所有者可看精简记录。平台恢复另记平台审计。无私人对话、源码、凭据或邀请链接 |

- 每个未删除空间恰有一条 `status=active AND role=owner` 的成员关系，账号是否启用单独判定。用 [partial_index](../../../../backend/app/db/indexes.py) 保证至多一条，至少一条由创建和交接事务保证。历史 `created_by` 仅作署名。
- 所有者转让按固定顺序先降旧、显式 flush、再升新，两步必须同事务完成。失效、冲突或审计失败全部回滚。并发转让、移除和接受要在同一空间行上串行复核，不能靠先查数量决定。
- 多实体写入统一锁顺序为涉及的账号按 ID 升序、空间按 ID 升序、成员或邀请、业务对象。先做廉价拒绝检查，短事务内通过 [db.tx](../../../../backend/app/db/tx.py) 的 `acquire_row_write_lock` 或条件更新重新读取，避免 ORM 旧实例。只在最终写入时持锁，普通读取、模型和渲染不持锁。写冲突走现有 `run_with_write_retry`，业务冲突不重试。
- 用户禁用与邀请发放、接受和转让共用账号行互斥。全部时间用 `UTCDateTime` 和 `utc_now()`，Editor 用 `parseApiDate()`。`touch` 只写本人关系，排序时明确空值最后，以空间 ID 稳定打破平局。

## 4. 内部 HTTP 草案

下表相对 `/api`，`{w}` 表示空间 ID，`{u}` 表示用户 ID，`{i}` 表示邀请 ID。全部通过 Cookie 登录和现有业务源校验。写 DTO 禁止未知字段，服务端从会话确定操作者。列表复用 `page/page_size` 和 `PagedResponse`。

| 方法与路径 | 调用方及输入 | 成功响应 |
| --- | --- | --- |
| `GET /workspaces`、`GET /workspaces/{w}` | 有效成员，列表可筛选 `status` 和 `relation=owned/joined` | `WorkspaceItem` 增 `my_role`、`my_membership_revision`、`permissions[]`、`owner_summary`、`member_count`、`collaboration_started_at`。`last_opened_at` 只代表当前用户 |
| `GET /workspaces/{w}/members` | 成员，按用户名或显示名在当前空间内查询 | 在册成员分页，含 `user_id/username/display_name/role/revision/joined_at`。仅所有者额外见账号是否可用 |
| `POST /workspaces/{w}/invitation-target` | 所有者，`{username}`，限流且不缓存 | `200`，只返回匹配账号的 `user_id/username/display_name` 供发送前核对，不创建邀请 |
| `POST /workspaces/{w}/invitations` | 所有者，`{username, expected_user_id, role}`。再核对账号与 ID，目标变化时返回 `409 INVITEE_CHANGED` | `201`，邀请 ID、目标摘要、角色、状态及到期时间。重复有效邀请返回 `409`，先撤回再换角色 |
| `GET /workspaces/{w}/invitations`、`DELETE /workspaces/{w}/invitations/{i}` | 所有者，列出待处理项或撤回 | 邀请分页或 `204`。撤回不删除历史 |
| `GET /me/workspace-invitations` | 本人，可在没有任何空间时调用 | 待处理项分页，含 ID、空间名和编码、邀请人摘要、角色、到期时间，不含项目及成员名单 |
| `POST /me/workspace-invitations/{i}/accept` 或 `/decline` | 收件人，无业务请求体 | 接受返回 `200 WorkspaceItem`，拒绝返回 `204`。同一收件人重复接受只在同一次加入仍有效时返回当前空间，不重新授予角色 |
| `PATCH /workspaces/{w}/members/{u}` | 所有者，`{role, expected_revision}` | `200`，更新后的成员。旧基线返回 `409` |
| `DELETE /workspaces/{w}/members/{u}`、`DELETE /workspaces/{w}/membership` | 所有者移除他人、本人退出，查询参数 `expected_revision` | `204`。旧页面的移除请求不能删除重新加入的成员 |
| `POST /workspaces/{w}/transfer-ownership` | 所有者，`{target_user_id, owner_revision, target_revision}` | `200`，按原所有者的新身份返回 `WorkspaceItem` |
| `GET /workspaces/{w}/membership-events` | 所有者，按时间倒序 | 成员变更摘要分页 |
| `GET /admin/users/{u}/owned-workspaces` | 平台管理员，仅限已停用所有者 | 仅列该账号拥有的空间 ID、名称、所有者版本与可接任编辑者摘要和版本，不提供任何内容链接 |
| `POST /admin/workspaces/{w}/recover-ownership` | 平台管理员，`{owner_user_id, owner_revision, target_user_id, target_revision, reason}` | `204`，复核原所有者仍停用，管理员不自动获权 |

保留 `PUT /workspaces/{w}/touch` 和现有更新、删除路径。归档空间摘要只给出识别信息、本人关系版本和可用的管理动作，避免借详情读取内容。空间详情需含 `my_membership_revision` 供退出和转让使用。将账号的角色和权限投影应用于列表、详情、创建、更新、接受和 touch 的每个返回点。与外部共用的 `WorkspaceItem` 需要拆出公共字段或按入口生成响应，不能让 PAT 得到未经 Scope 过滤的内部能力。

| 情况 | 拟议 HTTP 语义 |
| --- | --- |
| 登录态失效，成员资格失效，仍在空间但动作受限 | 沿用登录错误，内部非成员 `403 WORKSPACE_ACCESS_DENIED`，缺动作 `403 WORKSPACE_ACTION_DENIED`。前端区分重新登录、离开空间与降级只读 |
| 目标不存在、非本人邀请或跨空间子资源 | 邀请统一 `404 INVITATION_NOT_FOUND`，其他对象沿用既有隐藏语义。对已授权收件人可返回 `410 INVITATION_EXPIRED` |
| 非法角色、非启用用户、邀请重复、终态竞争 | `422`、`404 INVITEE_UNAVAILABLE`、`409 INVITATION_PENDING`、`409 INVITATION_CLOSED`。已是成员返回 `409 ALREADY_MEMBER` |
| 旧成员版本、所有者试图直接退出、交接人不符合条件 | `409 MEMBERSHIP_CONFLICT`、`409 OWNERSHIP_TRANSFER_REQUIRED`、`409 INVALID_TRANSFER_TARGET`。角色变化要先重验调用者权限 |
| 空间已归档、请求过频 | 成员对冻结内容操作返回 `409 WORKSPACE_ARCHIVED`，非成员不披露归档状态。定向邀请限流返回 `429` |

断网重试以当前服务端状态为准。成功响应丢失时先重读本人邀请、成员列表或空间详情，已经完成的操作不重复发事件。重复接受时收件人、空间、关系状态及 `accepted_membership_revision` 必须与当前有效关系完全一致，否则返回 `409 INVITATION_CLOSED`。改角色、移除再加入后旧链接均不能取回新关系。
