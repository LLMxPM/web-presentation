<!-- 文件功能：引导管理员检查挂载、另存恢复密钥、确认计划并提交首次备份。 -->
<template>
  <section class="space-y-4 rounded-ui-lg border border-border bg-surface p-5">
    <div class="flex flex-wrap items-center justify-between gap-3">
      <h2 class="font-semibold text-text-strong">{{ heading }}</h2>
      <UiButton v-if="overview.state !== 'unsupported'" size="sm" variant="secondary"
        :disabled="disabled" :loading="action === 'check'" @click="prepare('check')">重新检测</UiButton>
    </div>
    <p v-if="overview.notice" class="text-text-secondary">{{ overview.notice }}</p>
    <p v-if="overview.state === 'storage_unavailable'" class="text-text-secondary">
      旧版容器请保留原数据卷，将独立持久化目录挂载到 /app/backups 后重建容器。非容器部署请设置 BACKUP_ROOT 为独立目录的绝对路径。已配置时请核对挂载和读写权限。
    </p>
    <p v-if="overview.state === 'key_mismatch'" class="text-warning-strong">
      请恢复原数据卷中的 backup.key 或原 BACKUP_KEY_FILE。不要生成新密钥或清空仓库。
    </p>
    <p v-if="error" role="alert" class="text-danger">{{ error }}</p>
    <p v-if="checked" class="text-success" role="status">{{ checked }}</p>
    <template v-if="overview.state === 'not_initialized'">
      <p class="text-text-secondary">开始设置会检测存储并生成恢复密钥。确认保存密钥后才会执行首次备份。</p>
      <p class="text-xs text-text-muted">建议使用独立硬盘或 NAS。同一硬盘损坏时，业务数据和备份可能一起丢失。</p>
      <UiButton size="sm" :loading="action === 'initialize'" :disabled="disabled" @click="prepare('initialize')">
        开始设置
      </UiButton>
    </template>
    <template v-if="overview.state === 'key_pending'">
      <div class="flex flex-wrap items-center gap-2 text-xs text-text-secondary">
        <HardDrive class="h-4 w-4" /><span class="break-all">{{ overview.directory }}</span>
        <span>可用 {{ backupSize(overview.free_bytes) }}</span>
      </div>
      <p v-if="busy" role="status">正在创建并校验首次备份，成功后将自动保存策略。</p>
      <template v-else>
        <details v-if="last && (last.status === 'failed' || last.status === 'cancelled')"
          :key="last.id" :open="!checked && !error" class="text-xs text-text-secondary">
          <summary class="cursor-pointer">
            上次备份{{ last.status === 'failed' ? '失败' : '已取消' }}（{{ formatDateTime(last.finished_at ?? last.started_at) }}）· 计划尚未开启
          </summary>
          <p v-if="last.message" class="mt-1 break-words">{{ last.message }}</p>
        </details>
        <div class="space-y-3 border-t border-border-muted pt-4">
          <h3 class="font-medium">保存恢复密钥</h3>
          <p class="text-text-secondary">请将 backup.key 单独保存在安全的离线位置。启用后不再提供下载，丢失密钥将无法解密备份。</p>
          <p v-if="!secure && !overview.snapshots?.length" role="alert" class="text-warning-strong">
            当前使用 HTTP，管理员密码和恢复密钥可能被截获。建议使用 HTTPS，或在可信内网中操作。
          </p>
          <form v-if="!overview.snapshots?.length" class="flex flex-wrap items-center gap-2" @submit.prevent="download">
            <div class="w-full max-w-xs">
              <UiInput v-model="password" type="password" autocomplete="current-password"
                aria-label="当前管理员密码" placeholder="输入当前管理员密码" required />
            </div>
            <UiButton type="submit" size="sm" variant="secondary" :disabled="disabled || !password" :loading="action === 'download'">
              <Download class="h-4 w-4" />{{ downloaded ? '重新下载' : '下载恢复密钥' }}
            </UiButton>
          </form>
          <p v-else class="text-warning-strong">
            已有恢复点，请从数据卷另存密钥。
          </p>
          <label class="flex items-center gap-2">
            <UiCheckbox :model-value="confirmed" @update:model-value="confirmed = $event === true" />
            我已单独保存恢复密钥
          </label>
        </div>
        <form class="space-y-4 border-t border-border-muted pt-4" @submit.prevent="enable">
          <BackupPolicyFields v-model="policy" compact :timezone="overview.timezone" />
          <p v-if="policy.enabled" class="text-xs text-text-muted">
            日、周、月分别保留 {{ policy.daily }}、{{ policy.weekly }}、{{ policy.monthly }} 份。超出范围的自动恢复点会被清理。
          </p>
          <p class="text-xs text-text-muted">将备份所有工作空间，生成快照期间会暂停写入。首次恢复点保留至手动删除。</p>
          <UiButton size="sm" type="submit" :disabled="!confirmed || disabled" :loading="action === 'enable'">
            {{ policy.enabled ? '立即备份并开启计划' : '仅备份一次' }}
          </UiButton>
        </form>
      </template>
    </template>
  </section>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { Download, HardDrive } from '@lucide/vue'
import { backupSize, downloadBackupKey, enableBackup, prepareBackup } from '@/api/adminBackups'
import { getErrorMessage, resolveApiBaseUrl } from '@/api/http'
import { formatDateTime } from '@/utils/format'
import { UiButton, UiCheckbox, UiInput } from '@/components/ui'
import type { BackupOverview, BackupPolicy } from '@/types/api.generated'
import BackupPolicyFields from './BackupPolicyFields.vue'

const props = defineProps<{ overview: BackupOverview; busy: boolean }>()
const emit = defineEmits<{ refresh: [] }>()
const action = ref('')
const error = ref('')
const checked = ref('')
const password = ref('')
const downloaded = ref(false)
const confirmed = ref(false)
const policy = ref<BackupPolicy>({ ...props.overview.policy, enabled: true })
const disabled = computed(() => props.busy || !!action.value)
const last = computed(() => props.overview.jobs?.[0])
const heading = computed(() => ({
  not_initialized: '开启平台备份', key_pending: '首次备份', key_mismatch: '无法解锁备份仓库',
  storage_unavailable: '备份目录不可用', unsupported: '当前部署不支持平台备份', ready: '备份仓库未就绪',
})[props.overview.state ?? 'ready'])
const secure = [new URL(location.href), new URL(resolveApiBaseUrl(), location.href)].every(
  url => url.protocol === 'https:' || ['localhost', '127.0.0.1', '[::1]'].includes(url.hostname),
)

// 切换设置批次时不沿用上次对密钥的确认，轮询相同批次时保留用户输入。
watch(() => props.overview.setup_id, () => {
  password.value = ''
  checked.value = error.value = ''
  confirmed.value = downloaded.value = false
  policy.value = { ...props.overview.policy, enabled: true }
})

// 其他管理员发起新任务时，不能继续展示上一次复检的结果。
watch(() => last.value?.id, () => { checked.value = '' })

/** 每次只提交一个操作，服务端拒绝时保留可重试的当前表单。 */
async function submit(name: string, operation: () => Promise<void>) {
  if (disabled.value) return
  action.value = name
  error.value = checked.value = ''
  try {
    await operation()
  } catch (reason) {
    error.value = getErrorMessage(reason, '操作失败，请检查备份目录后重试。')
  } finally {
    action.value = ''
    if (name !== 'download') emit('refresh')
  }
}

/** 复检反馈只取本次请求的结果，历史任务和计划保持不变。 */
function prepare(name: 'initialize' | 'check') {
  return submit(name, async () => {
    const result = await prepareBackup(name)
    if (name !== 'check') return
    if (result.state && !['ready', 'key_pending', 'not_initialized'].includes(result.state)) {
      error.value = result.notice || '备份仓库不可用，请检查目录和密钥。'
      return
    }
    checked.value = '目录读写与锁检测通过。' + (result.notice || '') + '本次检测未执行备份。'
  })
}

/** 密码只用于本次验证，下载失败也清空输入。 */
function download() {
  return submit('download', async () => {
    try {
      await downloadBackupKey(password.value)
      downloaded.value = true
    } finally {
      password.value = ''
    }
  })
}

/** 后端在首次任务成功后提交策略，不另行调用保存接口。 */
function enable() {
  const id = props.overview.setup_id
  if (!id || !confirmed.value) return
  password.value = ''
  return submit('enable', async () => {
    await enableBackup({ setup_id: id, key_saved: true, policy: policy.value })
  })
}
</script>
