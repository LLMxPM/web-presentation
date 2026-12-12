<!-- 文件功能：编辑备份时间、日周月保留份数及可选文件范围，轮询不重置未保存内容。 -->
<template>
  <form class="space-y-4 rounded-ui-lg border border-border bg-surface p-4" @submit.prevent="submit">
    <div class="flex items-center justify-between gap-3">
      <h2 class="font-semibold text-text-strong">备份策略</h2>
      <UiButton type="submit" size="sm" variant="secondary" :disabled="!dirty || disabled" :loading="saving">保存策略</UiButton>
    </div>
    <div class="flex flex-wrap gap-x-6 gap-y-3">
      <label v-for="field in flags" :key="field.key" class="flex items-center gap-2">
        <UiCheckbox :model-value="!!draft[field.key]" @update:model-value="draft[field.key] = $event === true" />
        {{ field.label }}
      </label>
    </div>
    <div class="grid grid-cols-2 gap-3 xl:grid-cols-4">
      <UiFormField label="每日执行时间">
        <UiInput v-model="draft.time" type="time" required aria-label="每日执行时间" />
      </UiFormField>
      <UiFormField v-for="n in limits" :key="n.key" :label="n.label">
        <UiInput type="number" required :min="n.min" :max="n.max" :aria-label="n.label"
          :model-value="draft[n.key]" @update:model-value="draft[n.key] = $event === '' ? undefined : Number($event)" />
      </UiFormField>
    </div>
    <p class="text-xs leading-5 text-text-muted">按 {{ timezone }} 执行。自动备份成功后，保留各周期最新一份，重合的只存一次。手动备份需自行删除。所有备份均包含数据库、密钥、素材和 AI 附件。</p>
  </form>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { UiButton, UiCheckbox, UiFormField, UiInput } from '@/components/ui'
import type { BackupPolicy } from '@/types/api.generated'
import { createConfirm } from '@/utils/message'

const props = defineProps<{ policy: BackupPolicy; timezone: string; disabled: boolean; saving: boolean }>()
const emit = defineEmits<{ save: [policy: BackupPolicy] }>()
const draft = ref({ ...props.policy })
const dirty = computed(() => JSON.stringify(draft.value) !== JSON.stringify(props.policy))
const flags = [
  { key: 'enabled', label: '自动备份' }, { key: 'screenshots', label: '包含页面截图' },
  { key: 'builds', label: '包含构建产物' },
] as const
const limits = [
  { key: 'daily', label: '每日保留（份）', min: 1, max: 365 },
  { key: 'weekly', label: '每周保留（份）', min: 0, max: 104 },
  { key: 'monthly', label: '每月保留（份）', min: 0, max: 120 },
] as const

watch(() => props.policy, (next, previous) => {
  if (JSON.stringify(draft.value) === JSON.stringify(previous)) draft.value = { ...next }
})

/** 清理策略调整必须提示会影响历史自动恢复点。 */
async function submit() {
  if (!dirty.value || props.disabled || props.saving) return
  if (draft.value.enabled && !await createConfirm('备份期间会短暂暂停写入。自动备份成功后，超出保留范围的自动恢复点将永久删除。', '确认自动备份策略')) return
  emit('save', { ...draft.value })
}
</script>
