<!-- 文件功能：管理员备份概览、恢复点预检、任务反馈及安全的离线恢复引导。 -->
<template>
  <div class="min-w-0 space-y-4 pb-10 text-sm">
    <SettingsPageHeader title="备份与恢复" description="独立备份可用于迁移。轻量回滚点依赖现有对象存储。">
      <template #actions>
        <UiButton size="sm" variant="secondary" :loading="isFetching" @click="refetch()"><RefreshCw class="h-3.5 w-3.5" />刷新</UiButton>
        <UiButton v-if="data && data.state !== 'unsupported'" size="sm" variant="secondary"
          :disabled="busy" @click="wizard?.open()">从文件恢复</UiButton>
        <UiButton v-if="data?.available" size="sm" variant="secondary" :disabled="busy"
          @click="execute('create', undefined, otherMode)">
          {{ otherMode === 'lightweight' ? '创建轻量回滚点' : '创建独立备份' }}
        </UiButton>
        <UiButton v-if="data?.available" size="sm" :disabled="busy" @click="execute('create')"><DatabaseBackup class="h-3.5 w-3.5" />立即备份</UiButton>
      </template>
    </SettingsPageHeader>

    <p v-if="isError" role="alert" class="text-danger">读取备份状态失败，请刷新重试。</p>
    <p v-if="!data && isFetching" class="text-text-muted">正在读取备份仓库…</p>
    <BackupRestore ref="wizard" :session-id="data?.restore_session_id" @refresh="refetch()" />
    <p v-if="data?.restore_result" role="status" :class="data.restore_result === 'activated' ? 'text-success' : 'text-warning-strong'">
      {{ data.restore_result === 'activated' ? '上次恢复已启用，请检查项目、文件和自动备份计划。' : '上次恢复启动失败或中断，已回退至切换前的数据。' }}
    </p>
    <BackupExceptions v-if="data" :overview="data" :busy="busy" @refresh="refetch()" />
    <BackupSetup v-if="data && !data.available" :overview="data" :busy="busy" @refresh="refetch()" />

    <template v-if="data">
      <section v-if="data.available" class="rounded-ui-lg border border-border bg-surface">
        <div class="grid grid-cols-2 gap-4 p-4 xl:grid-cols-4">
          <div v-for="stat in stats" :key="stat.name" class="min-w-0">
            <p class="text-xs text-text-muted">{{ stat.name }}</p>
            <p class="mt-1 font-semibold tabular-nums text-text-strong">{{ stat.value }}</p>
          </div>
        </div>
        <div class="flex flex-wrap items-center gap-2 border-t border-border-muted px-4 py-2 text-xs text-text-muted">
          <ShieldCheck class="h-4 w-4 text-success" /> AES-256 加密
          <span class="break-all">{{ data.directory }}</span>
          <span class="ml-auto">可用 {{ backupSize(data.free_bytes) }}</span>
        </div>
      </section>
      <section v-if="running" class="space-y-2 rounded-ui-lg border border-border bg-surface p-4" aria-live="polite">
        <div class="flex items-center justify-between gap-3">
          <strong>{{ running.phase }}</strong>
          <UiButton v-if="running.action !== 'delete' && running.phase !== '回收过期备份'" size="sm" variant="secondary"
            :disabled="pending" @click="execute('cancel', running.id)">取消任务</UiButton>
        </div>
        <p v-if="data.maintenance" class="text-warning-strong">正在获取一致快照，业务写入已暂停。</p>
        <progress class="w-full" :value="running.total ? running.completed : undefined" :max="running.total || 1" />
        <p class="text-xs tabular-nums text-text-muted">
          {{ running.completed }} / {{ running.total }} 项 · {{ backupSize(running.processed_bytes) }} · {{ backupSize(running.bytes_per_second) }}/s
          <span v-if="running.remaining_seconds"> · 预计还需 {{ running.remaining_seconds }} 秒</span>
        </p>
      </section>
    </template>
    <template v-if="data?.available">
      <BackupPolicyForm v-if="data.policy" :policy="data.policy" :disabled="busy" :saving="saving"
        :timezone="data.timezone" @save="save" />

      <section class="min-w-0 rounded-ui-lg border border-border bg-surface">
        <h2 class="p-4 font-semibold text-text-strong">恢复点（{{ data.snapshots?.length }}）</h2>
        <div v-if="data.snapshots?.length" class="overflow-x-auto">
          <table class="w-full whitespace-nowrap text-left tabular-nums">
            <thead class="bg-surface-muted text-xs text-text-muted">
              <tr><th v-for="title in ['备份时间', '类型', '来源', '对象数', '逻辑大小', '本次新增', '操作']" :key="title" class="px-4 py-2 font-medium">{{ title }}</th></tr>
            </thead>
            <tbody class="divide-y divide-border-muted">
              <tr v-for="item in data.snapshots" :key="item.id">
                <td class="px-4 py-3">{{ formatDateTime(item.created_at) }}</td>
                <td class="px-4">{{ item.mode === 'lightweight' ? '轻量回滚点' : '独立备份' }}</td>
                <td class="px-4">{{ item.automatic ? '自动' : '手动' }}</td>
                <td class="px-4">{{ item.count }}</td>
                <td class="px-4">{{ backupSize(item.logical_bytes) }}</td>
                <td class="px-4">{{ backupSize(item.added_bytes) }}</td>
                <td class="px-3">
                  <div class="flex items-center gap-1">
                    <UiButton size="sm" variant="ghost" :disabled="busy" @click="execute('export', item.id)">下载备份</UiButton>
                    <UiButton v-if="item.database === 'sqlite'" size="sm" variant="ghost" :disabled="busy" @click="wizard?.open(item)">恢复</UiButton>
                    <UiButton size="sm" variant="ghost" @click="selected = item">详情</UiButton>
                    <UiButton size="sm" variant="ghost" :disabled="busy" @click="execute('verify', item.id)">校验</UiButton>
                    <UiIconButton label="删除恢复点" size="sm" variant="ghost" :disabled="busy" @click="execute('delete', item.id)"><Trash2 /></UiIconButton>
                  </div>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <p v-else class="px-4 pb-5 text-text-muted">还没有恢复点。点击「立即备份」创建第一份加密备份。</p>
      </section>

      <section v-if="data.jobs?.length" class="divide-y divide-border-muted rounded-ui-lg border border-border bg-surface">
        <h2 class="p-4 font-semibold text-text-strong">最近任务</h2>
        <div v-for="job in data.jobs" :key="job.id" class="flex items-center gap-3 px-4 py-3">
          <div class="min-w-0 flex-1 space-y-1">
            <div class="flex flex-wrap items-center gap-2">
              <span>{{ labels[job.action] }}</span>
              <UiBadge :tone="job.status === 'failed' ? 'danger' : job.status === 'succeeded' ? 'success' : 'neutral'">{{ states[job.status ?? 'running'] }}</UiBadge>
              <span class="text-xs text-text-muted">{{ formatDateTime(job.started_at) }} · {{ job.operator === 'scheduler' ? '自动' : '用户 ' + job.operator }} · {{ job.snapshot_id.slice(0, 8) }}</span>
            </div>
            <p v-if="job.message" class="break-all text-xs text-text-secondary">{{ job.message }}</p>
          </div>
          <a v-if="downloadable(job)" class="shrink-0 text-sm text-accent hover:underline" :href="downloadUrl(job.id)"
            download>下载加密包 · {{ backupSize(job.archive_bytes) }}</a>
          <UiButton v-if="job.status === 'failed' && job.action !== 'delete'" size="sm" variant="secondary"
            :disabled="busy" @click="execute(job.action, job.snapshot_id, job.mode ?? undefined)">重试</UiButton>
        </div>
      </section>
    </template>

    <UiDialog :open="!!selected" title="恢复点详情" @update:open="!$event && (selected = undefined)">
      <div v-if="selected" class="space-y-3 text-sm leading-6">
        <p>{{ formatDateTime(selected.created_at) }} · {{ selected.database }} · {{ selected.source }} · 应用 {{ selected.version }}</p>
        <p v-if="selected.mode === 'lightweight'" class="text-warning-strong">轻量回滚点只含文件引用。恢复前请核对目标实例的对象目录或 S3 连接。</p>
        <p v-else>数据库版本 {{ selected.revision }}，截图{{ selected.screenshots ? '已包含' : '已排除' }}，构建产物{{ selected.builds ? '已包含' : '已排除' }}。</p>
        <p>准备至少 {{ backupSize(selected.logical_bytes + selected.database_bytes) }} 可用空间。在对应版本的独立环境中挂载仓库和恢复密钥，设置 BACKUP_ROOT 和 BACKUP_KEY_FILE。</p>
        <p v-if="selected.database === 'postgresql'">通过 WP_RESTORE_DATABASE_URL 指定新库，连接用户需要建库权限。数据库空间需另外预留。</p>
        <code class="block break-all rounded-ui-md bg-surface-muted p-3 text-xs">python -m app.scripts.backup restore --snapshot {{ selected.id }} --destination /restore/new-data</code>
        <p v-if="selected.mode !== 'lightweight'">仅恢复到新目录，文件统一回填到本地。请先隔离原服务、数据库和对象桶，验证恢复结果后再切换。</p>
      </div>
      <template #footer>
        <UiButton variant="secondary" size="sm" @click="selected = undefined">关闭</UiButton>
        <UiButton size="sm" :disabled="busy" @click="verifySelected">恢复预检</UiButton>
      </template>
    </UiDialog>
  </div>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useQuery } from '@tanstack/vue-query'
import { DatabaseBackup, RefreshCw, ShieldCheck, Trash2 } from '@lucide/vue'
import { backupSize, fetchBackups, runBackup, saveBackupPolicy } from '@/api/adminBackups'
import SettingsPageHeader from '@/components/layout/SettingsPageHeader.vue'
import BackupPolicyForm from '@/components/settings/BackupPolicyForm.vue'
import BackupSetup from '@/components/settings/BackupSetup.vue'
import BackupExceptions from '@/components/settings/BackupExceptions.vue'
import BackupRestore from '@/components/settings/BackupRestore.vue'
import { resolveApiBaseUrl } from '@/api/http'
import { parseApiDate } from '@/utils/timezone'
import { UiBadge, UiButton, UiDialog, UiIconButton } from '@/components/ui'
import type { BackupJob, BackupPolicy, BackupSnapshot } from '@/types/api.generated'
import { formatDateTime } from '@/utils/format'
import { createConfirm, Message } from '@/utils/message'

const labels = { create: '创建备份', verify: '恢复预检', delete: '删除恢复点', export: '导出备份' }
const wizard = ref<InstanceType<typeof BackupRestore>>()
const awaitingDownload = ref('')
const states = { running: '进行中', succeeded: '成功', failed: '失败', cancelled: '已取消' }
const pending = ref(false)
const saving = ref(false)
const selected = ref<BackupSnapshot>()
const { data, isError, isFetching, refetch } = useQuery({
  queryKey: ['admin-backups'], queryFn: fetchBackups,
  refetchInterval: query => query.state.data?.jobs?.some(job => job.status === 'running') ? 1500 : 30000,
})
const otherMode = computed(() => data.value?.policy?.mode === 'lightweight' ? 'independent' : 'lightweight')
const running = computed(() => data.value?.jobs?.find(job => job.status === 'running'))
/** 使用同源附件流，下载过程中不在前端缓存整个备份。 */
function downloadUrl(id: string) {
  return resolveApiBaseUrl().replace(/\/$/, '') + '/admin/backups/exports/' + id + '/download'
}

/** 只有本会话生成、仍有源恢复点的包可以再次下载。 */
function downloadable(job: BackupJob) {
  return job.status === 'succeeded' && job.download_until && parseApiDate(job.download_until).getTime() > Date.now()
    && data.value?.snapshots?.some(item => item.id === job.snapshot_id)
}

// 仅响应本页主动发起的下载，刷新和历史任务不会重复弹出附件。
watch(data, overview => {
  const job = overview?.jobs?.find(row => row.id === awaitingDownload.value)
  if (!job || job.status === 'running') return
  awaitingDownload.value = ''
  if (!downloadable(job)) return
  const link = document.createElement('a')
  link.href = downloadUrl(job.id)
  link.download = ''
  link.click()
})
const busy = computed(() => !!running.value || pending.value || saving.value)
const stats = computed(() => {
  const latest = data.value?.snapshots?.[0]
  return [
    { name: '最近备份', value: latest ? formatDateTime(latest.created_at) : '尚无备份' },
    { name: '下次自动备份', value: data.value?.next_run ? formatDateTime(data.value.next_run) : '未开启' },
    { name: '受保护数据', value: backupSize(latest?.logical_bytes) },
    { name: '仓库占用', value: backupSize(data.value?.used_bytes) },
  ]
})

/** 手动备份和永久删除均先提示影响范围。 */
async function execute(action: BackupJob['action'] | 'cancel', id?: string, mode?: BackupPolicy['mode']) {
  const kind = mode ?? data.value?.policy?.mode ?? 'independent'
  const scope = kind === 'lightweight' ? '创建轻量回滚点，不复制对象文件。' : '创建独立备份，包含素材和 AI 附件。'
  if (action === 'create' && !await createConfirm(scope + '生成快照期间会暂停写入。手动备份需要自行删除。', '立即备份')) return
  if (action === 'delete' && !await createConfirm('永久删除恢复点 ' + id?.slice(0, 8) + ' 和仅由它引用的文件？', '删除恢复点', { dangerous: true, confirmLabel: '永久删除' })) return
  pending.value = true
  try {
    const result = await runBackup(action, id, action === 'create' ? kind : undefined)
    if (action === 'export') {
      awaitingDownload.value = result.id
      Message.success('正在打包，完成后将自动下载。请单独保管原恢复密钥。')
    }
    await refetch()
  } catch (error) {
    Message.error(error instanceof Error ? error.message : '备份操作失败')
  } finally {
    pending.value = false
  }
}

/** 预检完成状态显示在任务记录中，不直接改写业务数据。 */
function verifySelected() {
  const id = selected.value?.id
  selected.value = undefined
  if (id) void execute('verify', id)
}

/** 保存成功后重新读取按后端时区计算的计划。 */
async function save(policy: BackupPolicy) {
  saving.value = true
  try {
    await saveBackupPolicy(policy)
    await refetch()
    Message.success('备份策略已保存')
  } catch (error) {
    Message.error(error instanceof Error ? error.message : '策略保存失败')
  } finally {
    saving.value = false
  }
}
</script>
