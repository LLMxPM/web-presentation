<!-- 文件功能：显示轻量恢复后的存储重绑与失败任务中的历史文件确认入口。 -->
<template>
  <section v-if="overview.can_rebind || failures.length" class="space-y-3 rounded-ui-lg border border-border bg-surface p-4">
    <div v-if="overview.can_rebind" class="flex flex-wrap items-center justify-between gap-3">
      <p>轻量恢复已完成。若需接回其他存储，可重新关联一次，文件不会自动搬迁。</p>
      <UiButton size="sm" variant="secondary" :disabled="busy" @click="open()">重新接入存储</UiButton>
    </div>
    <div v-for="entry in failures" :key="entry.key" class="flex flex-wrap items-center justify-between gap-2">
      <span>工作空间 {{ entry.item.workspace_id }} · {{ entry.item.kind === 'history' ? '历史素材' : '历史图片' }}
        #{{ entry.item.record_id }} 缺失。请优先补回原件，仅空间所有者可确认。</span>
      <UiButton size="sm" variant="secondary" :disabled="busy" @click="open(entry)">确认放弃历史文件</UiButton>
    </div>
    <UiDialog :open="visible" :title="selected ? '放弃这条历史文件引用' : '重新接入对象存储'" @update:open="close">
      <form class="space-y-3 text-sm" @submit.prevent="submit">
        <p v-if="selected" class="text-warning-strong">
          确认工作空间 {{ selected.item.workspace_id }} 的历史记录 #{{ selected.item.record_id }} 原件已永久丢失。
          此操作保留文字与缺失标记，后续备份将不再包含该历史文件。已有备份保持不变。
        </p>
        <template v-else>
          <UiRadioGroup :model-value="form.driver" orientation="horizontal"
            :options="[{ label: '部署的本地目录', value: 'local' }, { label: 'S3 兼容存储', value: 's3' }]"
            @update:model-value="form.driver = $event === 's3' ? 's3' : 'local'" />
          <p class="text-warning-strong">请确认目标属于当前实例。接入后所有工作空间将使用该存储，原文件不会迁移。</p>
          <template v-if="form.driver === 's3'">
            <UiInput v-model="form.endpoint" aria-label="端点" placeholder="端点 URL（默认 AWS）" />
            <UiInput v-model="form.region" aria-label="区域" placeholder="区域" />
            <UiInput v-model="form.bucket" required aria-label="存储桶" placeholder="存储桶" />
            <UiInput v-model="form.access_key" required autocomplete="off" aria-label="Access Key" placeholder="Access Key" />
            <UiInput v-model="form.secret_key" type="password" required autocomplete="new-password" aria-label="Secret Key" placeholder="Secret Key" />
          </template>
        </template>
        <UiInput v-model="form.password" required type="password" autocomplete="current-password" aria-label="当前管理员密码" placeholder="当前管理员密码" />
        <p v-if="error" role="alert" class="text-danger">{{ error }}</p>
        <div class="flex justify-end gap-2">
          <UiButton type="button" variant="secondary" :disabled="pending" @click="close">取消</UiButton>
          <UiButton type="submit" :loading="pending" :disabled="busy || !form.password">{{ selected ? '确认放弃' : '确认接入' }}</UiButton>
        </div>
      </form>
    </UiDialog>
  </section>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import type { BackupOverview, MissingRecord, StorageRebind } from '@/types/api.generated'
import { abandonBackupRecord, rebindBackupStorage } from '@/api/adminBackups'
import { getErrorMessage } from '@/api/http'
import { UiButton, UiDialog, UiInput, UiRadioGroup } from '@/components/ui'
import { Message } from '@/utils/message'

const props = defineProps<{ overview: BackupOverview; busy: boolean }>()
const emit = defineEmits<{ refresh: [] }>()
type Entry = { key: string; id: string; item: MissingRecord }
const selected = ref<Entry>()
const visible = ref(false)
const pending = ref(false)
const error = ref('')
const form = ref<StorageRebind>({ driver: 'local', password: '' })
const handled = ref(new Set<string>())
const failures = computed(() => {
  const job = props.overview.jobs?.find(row => row.action === 'create')
  if (!job || job.status !== 'failed') return []
  return (job.missing ?? []).map(item => ({ id: job.id, key: [job.id, item.kind, item.record_id].join('-'), item }))
    .filter(row => !handled.value.has(row.key))
})

/** 每次打开只处理选中的记录，禁止沿用其他操作的凭据。 */
function open(entry?: Entry) {
  selected.value = entry
  error.value = ''
  visible.value = true
}

/** 关闭时立即释放密码和密钥。 */
function close() {
  if (pending.value) return
  form.value = { driver: 'local', password: '' }
  visible.value = false
}

/** 服务端二次校验管理员身份、目标及权限。 */
async function submit() {
  if (pending.value || props.busy) return
  pending.value = true
  try {
    const row = selected.value
    if (row) {
      await abandonBackupRecord(row.id, row.item, form.value.password)
      handled.value.add(row.key)
      Message.success('历史文件已标记为缺失，请重新备份')
    } else {
      await rebindBackupStorage(form.value)
      Message.success('存储连接已更新')
    }
    pending.value = false
    close()
    emit('refresh')
  } catch (err) {
    error.value = getErrorMessage(err, '操作失败，请核对存储和权限')
  } finally {
    pending.value = false
  }
}
</script>
