/** 文件功能：工作空间成员管理、邀请收件箱和应急交接接口。 */
import { http } from '@/api/http'
import type { PagedResponse, WorkspaceItem } from '@/types/api'
import type { EventItem, InvitationItem, MemberItem, Person, RecoveryItem } from '@/types/api.generated'

export type AssignableRole = 'member' | 'viewer'
export const roleLabels: Record<string, string> = { owner: '所有者', member: '编辑者', viewer: '只读' }
const inbox = '/me/workspace-invitations'
const spacePath = (id: number) => `/workspaces/${id}`
export const pageSize = 12

/** 分页读取指定关系，避免在工作空间切换后复用前一个账号的成员摘要。 */
async function list<T>(url: string, page: number) {
  return (await http.get<PagedResponse<T>>(url, { params: { page, page_size: pageSize } })).data
}

export const membership = {
  members: (id: number, page: number) => list<MemberItem>(`${spacePath(id)}/members`, page),
  events: (id: number, page: number) => list<EventItem>(`${spacePath(id)}/membership-events`, page),
  incoming: (page: number) => list<InvitationItem>(inbox, page),
  outgoing: (id: number, page: number) => list<InvitationItem>(`${spacePath(id)}/invitations`, page),
  /** 核对用户名后用固定账号 ID 发送，防止确认期间更换收件人。 */
  lookup: async (id: number, username: string) =>
    (await http.post<Person>(`${spacePath(id)}/invitation-target`, { username })).data,
  invite: (id: number, person: Person, role: AssignableRole) =>
    http.post(`${spacePath(id)}/invitations`, { username: person.username, expected_user_id: person.user_id, role }),
  withdraw: (id: number, iid: string) => http.delete(`${spacePath(id)}/invitations/${iid}`),
  accept: async (iid: string) => (await http.post<WorkspaceItem>(`${inbox}/${iid}/accept`)).data,
  decline: (iid: string) => http.post(`${inbox}/${iid}/decline`),
  change: (id: number, member: MemberItem, role: AssignableRole) =>
    http.patch(`${spacePath(id)}/members/${member.user_id}`, { role, expected_revision: member.revision }),
  remove: (id: number, member: MemberItem) =>
    http.delete(`${spacePath(id)}/members/${member.user_id}`, { params: { expected_revision: member.revision } }),
  leave: (space: WorkspaceItem) =>
    http.delete(`${spacePath(space.id)}/membership`, { params: { expected_revision: space.my_membership_revision } }),
  transfer: (space: WorkspaceItem, target: MemberItem) =>
    http.post(`${spacePath(space.id)}/transfer-ownership`, { target_user_id: target.user_id,
      target_revision: target.revision, owner_revision: space.my_membership_revision }),
  recoverable: async (uid: number) => (await http.get<RecoveryItem[]>(`/admin/users/${uid}/owned-workspaces`)).data,
  /** 应急交接只允许转给在册的已启用编辑者，并将交接原因写入审计。 */
  recover: (uid: number, space: RecoveryItem, target: MemberItem, reason: string) =>
    http.post(`/admin/workspaces/${space.workspace_id}/recover-ownership`, { owner_user_id: uid,
      owner_revision: space.owner_revision, target_user_id: target.user_id, target_revision: target.revision, reason }),
}
