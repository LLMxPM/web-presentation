<!-- 文件功能：引导平台管理员选择恢复来源、预检、创建独立副本，并在 Lite 上确认切换。 -->
<template>
  <div v-if="status && !visible" class="flex items-center justify-between rounded-ui-lg border border-border bg-surface p-4">
    <span>平台恢复 · {{ title }}</span>
    <UiButton size="sm" variant="secondary" @click="visible = true">查看恢复进度</UiButton>
  </div>
  <UiDialog :open="visible" title="恢复平台备份" description="恢复范围包括所有用户和工作空间。"
    body-preset="auto" @update:open="close">
    <div class="space-y-4 text-sm leading-6">
      <ol class="flex items-center gap-2 text-xs">
        <li v-for="(step, index) in ['选择来源', '预检备份', '恢复副本', '启用数据']" :key="step"
          class="flex-1 border-t-2 pt-2" :aria-current="index === stage ? 'step' : undefined"
          :class="index <= stage ? 'border-accent text-accent' : 'border-border text-text-muted'">
          {{ index + 1 }}. {{ step }}
        </li>
      </ol>
      <h3 class="font-semibold text-text-strong">{{ title }}</h3>
      <template v-if="fromFile && stage === 0">
        <p>请选择从平台下载的加密 ZIP 包及对应的 backup.key。仅导入可信来源的 SQLite 备份。</p>
        <UiFileInput v-model="file" label="加密备份包" accept=".zip" :disabled="pending" />
        <UiFileInput v-model="key" label="原恢复密钥" accept=".key" :disabled="pending" />
        <p v-if="status?.size" class="text-text-secondary">已上传 {{ backupSize(status.received) }} / {{ backupSize(status.size) }}</p>
      </template>
      <div v-if="snapshot" class="rounded-ui-md bg-surface-muted p-3">
        <p class="font-medium">{{ formatDateTime(snapshot.created_at) }} · {{ snapshot.database }} · {{ snapshot.source }}</p>
        <p>{{ snapshot.count }} 项 · {{ backupSize(snapshot.logical_bytes) }} · 应用 {{ snapshot.version }}</p>
        <p v-if="snapshot.mode === 'lightweight'" class="text-warning-strong">
          轻量回滚点不含原始文件。将连接{{ status?.use_historical || (state === 'checked' && historical)
            ? status?.historical_target : status?.storage_target || '当前实例的对象存储' }}。请核对存储归属，启用后可重新接入。
        </p>
        <p v-else>独立备份 · 截图{{ snapshot.screenshots ? '已包含' : '已排除' }}，构建包{{ snapshot.builds ? '已包含' : '已排除' }}</p>
        <p class="break-all text-xs text-text-muted">数据库版本 {{ snapshot.revision }}</p>
      </div>
      <label v-if="state === 'checked' && status?.historical_target" class="flex items-start gap-2">
        <UiCheckbox :model-value="historical" :disabled="pending" @update:model-value="historical = $event === true" />
        接入 {{ status.historical_target }} 的原对象目录。后续修改和删除会直接作用于原文件。
      </label>
      <p v-if="state === 'checked'">
        备份包与版本检查通过。恢复需要 {{ backupSize(status?.required_bytes) }}，可用 {{ backupSize(status?.free_bytes) }}。
        将创建独立副本，当前服务继续运行。
      </p>
      <p v-if="state === 'ready'" role="status" class="text-success">副本校验通过，当前服务仍在使用原数据。</p>
      <p v-if="state === 'ready' && status?.can_activate" class="text-warning-strong">
        启用会暂停写入并重启服务。所有用户的数据将回到所选时间，之后的变更只保留在原副本中。
        启用后请使用备份时的账号和密码重新登录。启动失败将自动回退。
      </p>
      <p v-if="status && !status.can_activate && ['ready', 'checked'].includes(state)" class="text-warning-strong">
        当前部署仅支持临时恢复演练。副本一小时后清理，正式切换请使用详情中的离线恢复命令。
      </p>
      <p v-if="state === 'activating'">正在等待服务重启，连接可能暂时中断。切换后请重新登录并核对数据。</p>
      <progress v-if="working || pending" class="w-full" :value="fraction" max="1" />
      <p v-if="insecure && (needsPassword || (!snapshot && stage === 0))" class="text-warning-strong">
        当前使用 HTTP，密码或密钥可能被截获。建议通过 HTTPS 或可信内网操作。
      </p>
      <UiInput v-if="needsPassword" v-model="password" type="password" autocomplete="current-password"
        aria-label="当前管理员密码" placeholder="输入当前管理员密码" :disabled="pending" />
      <p v-if="error || status?.message" role="alert" class="text-danger">{{ error || status?.message }}</p>
    </div>
    <template #footer>
      <UiButton v-if="status && !finished && state !== 'activating'" size="sm" variant="ghost"
        :disabled="pending && state !== 'uploading'" @click="cancel">{{ state === 'ready' ? '丢弃副本' : '取消恢复' }}</UiButton>
      <UiButton size="sm" variant="secondary" @click="close">{{ working ? '后台运行' : '关闭' }}</UiButton>
      <UiButton v-if="stage === 0 && !finished" size="sm" :loading="pending" :disabled="fromFile && (!file || !key)"
        @click="preflight">开始预检</UiButton>
      <UiButton v-if="needsPassword" size="sm" :loading="pending" :disabled="!password" @click="confirm">
        {{ state === 'ready' ? '确认切换并重启' : '恢复到新副本' }}
      </UiButton>
    </template>
  </UiDialog>
</template>

<script setup lang="ts">
import { computed, onUnmounted, ref, watch } from 'vue'
import { isAxiosError } from 'axios'
import { backupSize } from '@/api/adminBackups'
import { beginRestore, restoreAction, restoreStatus, sendPart } from '@/api/backupRestore'
import { getErrorMessage, resolveApiBaseUrl } from '@/api/http'
import { UiButton, UiCheckbox, UiDialog, UiFileInput, UiInput } from '@/components/ui'
import type { BackupSnapshot, RestoreStatus } from '@/types/api.generated'
import { formatDateTime } from '@/utils/format'

const emit = defineEmits<{ refresh: [] }>()
const props = defineProps<{ sessionId?: string | null }>()
const visible = ref(false)
const status = ref<RestoreStatus>()
const selected = ref<BackupSnapshot>()
const file = ref<File>()
const key = ref<File>()
const historical = ref(false)
const password = ref('')
const pending = ref(false)
const error = ref('')
const insecure = [location.href, resolveApiBaseUrl()].some(value => {
  const url = new URL(value, location.href)
  return url.protocol === 'http:' && !['localhost', '127.0.0.1', '[::1]'].includes(url.hostname)
})
const state = computed(() => status.value?.state ?? 'selected')
const snapshot = computed(() => status.value?.snapshot ?? selected.value)
const fromFile = computed(() => status.value ? status.value.size > 0 : !selected.value)
const finished = computed(() => ['failed', 'cancelled', 'activated', 'rolled_back'].includes(state.value))
const working = computed(() => ['checking', 'restoring', 'activating'].includes(state.value))
const needsPassword = computed(() => state.value === 'checked' || (state.value === 'ready' && status.value?.can_activate))
const stage = computed(() => ['ready', 'activating'].includes(state.value) ? 3
  : ['checked', 'restoring'].includes(state.value) ? 2 : ['selected', 'uploading'].includes(state.value) ? 0 : 1)
const title = computed(() => status.value?.phase || ({
  selected: '确认备份来源', uploading: '上传加密备份', checking: '正在预检', checked: '预检通过',
  restoring: '正在恢复', ready: '副本已就绪', activating: '正在切换', failed: '恢复失败',
  cancelled: '已取消', activated: '已启用', rolled_back: '已回退',
})[state.value])
const fraction = computed(() => {
  const s = status.value
  if (s?.state === 'uploading') return (s.received ?? 0) / s.size
  return s?.total ? (s.completed ?? 0) / s.total : undefined
})
let timer: ReturnType<typeof setTimeout>
let cancelled = false
let disposed = false

/** 已有会话优先恢复进度，防止重复创建副本。 */
function open(item?: BackupSnapshot) {
  cancelled = false
  if (!status.value || finished.value) {
    status.value = undefined
    selected.value = item
    error.value = ''
    key.value = file.value = undefined
  }
  visible.value = true
}
defineExpose({ open })

/** 关闭窗口不取消后台任务。 */
function close() {
  historical.value = false
  visible.value = false
  password.value = ''
  if (finished.value) status.value = undefined
  if (!pending.value) key.value = file.value = undefined
}

/** 轮询仅在实际后台阶段运行，密码、密钥和确认标识不写入浏览器存储。 */
function update(value: RestoreStatus) {
  status.value = value
  clearTimeout(timer)
  if (finished.value) emit('refresh')
  if (working.value && !disposed) timer = setTimeout(() => refresh(value.id), 1200)
}

/** 服务切换期间允许短暂断线，旧会话失效由统一登录拦截器处理。 */
async function refresh(id: string) {
  try {
    const next = await restoreStatus(id)
    if (!pending.value && (!status.value || status.value.id === id)) update(next)
    else if (pending.value && !disposed) timer = setTimeout(() => refresh(id), 1200)
  } catch (reason) {
    if (isAxiosError(reason) && [401, 403, 410].includes(reason.response?.status ?? 0)) {
      status.value = undefined
      close()
      emit('refresh')
    } else if (!disposed) timer = setTimeout(() => refresh(id), 2500)
  }
}
// 刷新或换标签页后按后端绑定的当前登录会话找回任务。
watch(() => props.sessionId, id => {
  if (id && !status.value && !pending.value) void refresh(id)
}, { immediate: true })
onUnmounted(() => { disposed = true; clearTimeout(timer) })

/** 网络失败时保留已上传位置，重新选择同一个文件即可继续。 */
async function submit(action: () => Promise<void>) {
  if (pending.value) return
  pending.value = true
  error.value = ''
  try {
    await action()
  } catch (reason) {
    if (!cancelled) error.value = getErrorMessage(reason, '操作失败，请重试。')
  } finally {
    pending.value = false
    password.value = ''
  }
}

/** 密钥随预检单独提交。浏览器一次只读一个分片。 */
function preflight() {
  cancelled = false
  return submit(async () => {
    const source = file.value
    const secret = key.value
    if (fromFile.value && (!source || !secret || secret.size > 128 || !source.size)) throw new Error('请检查备份包与密钥文件。')
    const current = status.value ?? await beginRestore(selected.value ? { snapshot_id: selected.value.id } : { size: source!.size })
    update(current)
    if (current.size && current.size !== source?.size) throw new Error('请选择原备份文件或先取消恢复。')
    while (source && (status.value!.received ?? 0) < current.size) {
      const next = await sendPart(status.value!, source)
      if (cancelled || disposed) return
      update(next)
    }
    if (!cancelled) update(await restoreAction(current, 'preflight', await secret?.text()))
    key.value = file.value = undefined
  })
}

/** 服务端分别验证生成副本和切换操作的密码。 */
function confirm() {
  return submit(async () => {
    if (state.value === 'checked' && historical.value && status.value?.historical_target) {
      update(await restoreAction(status.value, 'execute', password.value, true))
    } else {
      update(await restoreAction(status.value!, state.value === 'ready' ? 'activate' : 'execute', password.value))
    }
  })
}

/** 取消正在上传的文件时，忽略尚未返回的分片响应。 */
async function cancel() {
  cancelled = true
  try {
    update(await restoreAction(status.value!, 'cancel'))
  } catch (reason) {
    error.value = getErrorMessage(reason)
  }
}
</script>
