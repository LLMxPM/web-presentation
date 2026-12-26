/** 文件功能：提供管理员备份策略、恢复点和任务接口，复用后端生成的契约。 */
import { http } from '@/api/http'
import type { MissingRecord, StorageRebind, BackupActivation, BackupJob, BackupOverview, BackupPolicy } from '@/types/api.generated'
import { downloadBlob } from '@/utils/zip-download'

const root = '/admin/backups'

/** 轮询当前任务和仓库状态。 */
export async function fetchBackups() {
  return (await http.get<BackupOverview>(root)).data
}

/** 显式检测存储或初始化，轮询不承担写入职责。 */
export async function prepareBackup(action: 'check' | 'initialize') {
  return (await http.post<BackupOverview>(root + '/' + action)).data
}

/** 按文本接收响应使 JSON 错误可读，下载内容只用于本次另存。 */
export async function downloadBackupKey(password: string) {
  const response = await http.post<string>(root + '/recovery-key/download', { password })
  if (!/^[A-Za-z0-9_-]{43}=$/.test(response.data)) throw new Error('密钥下载不完整，请重试。')
  downloadBlob(new Blob([response.data], { type: 'application/octet-stream' }), 'backup.key')
}

/** 首次任务受理后由概览轮询跟踪，策略随任务成功提交。 */
export async function enableBackup(payload: BackupActivation) {
  return (await http.post<BackupJob>(root + '/enable', payload)).data
}

/** 仅更新已启用仓库的策略。 */
export async function saveBackupPolicy(policy: BackupPolicy) {
  return (await http.put<BackupPolicy>(root + '/policy', policy)).data
}

/** 触发操作，所有长耗时任务均通过概览查询终态。 */
export async function runBackup(action: BackupJob['action'] | 'cancel', id = '', mode?: BackupPolicy['mode']) {
  const base = root + '/snapshots'
  if (action === 'delete') return (await http.delete<BackupJob>(base + '/' + id)).data
  const url = action === 'cancel' ? root + '/jobs/' + id + '/cancel'
    : action === 'verify' ? base + '/' + id + '/verify'
    : action === 'export' ? base + '/' + id + '/exports' : mode ? base + '?mode=' + mode : base
  return (await http.post<BackupJob>(url)).data
}

/** 以二进制单位显示逻辑容量、已用空间及处理速度。 */
export function backupSize(value = 0) {
  const power = Math.min(4, Math.floor(Math.log(Math.max(1, value)) / Math.log(1024)))
  return (value / 1024 ** power).toFixed(power ? 1 : 0) + ' ' + ['B', 'KiB', 'MiB', 'GiB', 'TiB'][power]
}

/** 确认失败任务中一条已丢失的历史记录，后台会重新校验。 */
export async function abandonBackupRecord(id: string, record: MissingRecord, password: string) {
  await http.post(root + '/jobs/' + id + '/abandon', { record, password })
}

/** 仅轻量恢复后的实例可重新关联目标存储。 */
export async function rebindBackupStorage(payload: StorageRebind) {
  await http.post(root + '/rebind', payload)
}
