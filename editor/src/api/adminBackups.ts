/** 文件功能：提供管理员备份策略、恢复点和任务接口，复用后端生成的契约。 */
import { http } from '@/api/http'
import type { BackupJob, BackupOverview, BackupPolicy } from '@/types/api.generated'

const root = '/admin/backups'

/** 轮询当前任务和仓库状态。 */
export async function fetchBackups() {
  return (await http.get<BackupOverview>(root)).data
}

/** 保存管理员设置，目录和密钥只允许部署侧设置。 */
export async function saveBackupPolicy(policy: BackupPolicy) {
  return (await http.put<BackupPolicy>(root + '/policy', policy)).data
}

/** 触发操作，所有长耗时任务均通过概览查询终态。 */
export async function runBackup(action: BackupJob['action'] | 'cancel', id = '') {
  const base = root + '/snapshots'
  if (action === 'delete') return (await http.delete<BackupJob>(base + '/' + id)).data
  const url = action === 'cancel' ? root + '/jobs/' + id + '/cancel'
    : action === 'verify' ? base + '/' + id + '/verify' : base
  return (await http.post<BackupJob>(url)).data
}

/** 以二进制单位显示逻辑容量、已用空间及处理速度。 */
export function backupSize(value = 0) {
  const power = Math.min(4, Math.floor(Math.log(Math.max(1, value)) / Math.log(1024)))
  return (value / 1024 ** power).toFixed(power ? 1 : 0) + ' ' + ['B', 'KiB', 'MiB', 'GiB', 'TiB'][power]
}
