/** 文件功能：平台恢复会话、分片上传与两次独立授权，密钥只用于预检。 */
import { http } from '@/api/http'
import type { RestoreSource, RestoreStatus } from '@/types/api.generated'

const root = '/admin/backups/restores'

/** 从登录会话查询进度，重启阶段由向导自行处理临时断线。 */
export async function restoreStatus(id: string) {
  return (await http.get<RestoreStatus>(root + '/' + id)).data
}

/** 服务端分配私有目标，不接受文件路径。 */
export async function beginRestore(payload: RestoreSource) {
  return (await http.post<RestoreStatus>(root, payload)).data
}

/** 每次仅发送一个分片，支持从服务端最近一次接收位置继续。 */
export async function sendPart(status: RestoreStatus, file: File) {
  const offset = status.received ?? 0
  const step = status.part_size!
  const bytes = await file.slice(offset, offset + step).arrayBuffer()
  const headers: Record<string, string> = { 'Content-Type': 'application/octet-stream' }
  if (globalThis.crypto?.subtle) {
    const digest = await crypto.subtle.digest('SHA-256', bytes)
    headers['X-Part-SHA256'] = Array.from(new Uint8Array(digest), v => v.toString(16).padStart(2, '0')).join('')
  }
  return (await http.put<RestoreStatus>(root + '/' + status.id + '/parts/' + offset / step, bytes,
    { headers, timeout: 120000 })).data
}

/** 恢复副本和切换分别校验密码，避免跨阶段持有凭证。 */
export async function restoreAction(status: RestoreStatus, action: 'preflight' | 'execute' | 'activate' | 'cancel', value = '', useHistorical = false) {
  const payload = action === 'cancel' ? undefined : action === 'preflight' ? { key: value || null }
    : { password: value, confirmation: status.confirmation, ...(action === 'execute' && useHistorical ? { use_historical: true } : {}) }
  return (await http.post<RestoreStatus>(root + '/' + status.id + '/' + action, payload)).data
}
