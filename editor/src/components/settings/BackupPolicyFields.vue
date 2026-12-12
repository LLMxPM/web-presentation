<!-- 文件功能：首次开启与后续设置共用备份时间、范围和保留规则。 -->
<template>
  <div class="flex flex-wrap items-center gap-3">
    <label class="flex items-center gap-2">
      <UiCheckbox :model-value="!!draft.enabled" @update:model-value="draft.enabled = $event === true" />
      自动备份
    </label>
    <label v-if="draft.enabled" class="flex flex-wrap items-center gap-2">
      每天
      <div class="w-32">
        <UiInput v-model="draft.time" type="time" required aria-label="每日执行时间" />
      </div>
      <span class="text-xs text-text-muted">{{ timezone }}</span>
    </label>
  </div>
  <details :open="!compact" class="space-y-3">
    <summary class="cursor-pointer text-sm text-text-secondary">高级设置 · 备份范围与保留份数</summary>
    <div class="flex flex-wrap gap-x-6 gap-y-3">
      <label v-for="field in flags" :key="field.key" class="flex items-center gap-2">
        <UiCheckbox :model-value="!!draft[field.key]" @update:model-value="draft[field.key] = $event === true" />
        {{ field.label }}
      </label>
    </div>
    <div class="grid gap-3 sm:grid-cols-3">
      <UiFormField v-for="n in limits" :key="n.key" :label="n.label">
        <UiInput type="number" required :min="n.min" :max="n.max" :aria-label="n.label"
          :model-value="draft[n.key]" @update:model-value="draft[n.key] = $event === '' ? undefined : Number($event)" />
      </UiFormField>
    </div>
    <p class="text-xs leading-5 text-text-muted">所有备份均包含数据库、业务密钥、素材和 AI 附件。自动备份保留各周期最新一份，重合的只存一次。手动备份需自行删除。</p>
  </details>
</template>

<script setup lang="ts">
import { UiCheckbox, UiFormField, UiInput } from '@/components/ui'
import type { BackupPolicy } from '@/types/api.generated'

defineProps<{ timezone: string; compact?: boolean }>()
const draft = defineModel<BackupPolicy>({ required: true })
const flags = [
  { key: 'screenshots', label: '包含页面截图' },
  { key: 'builds', label: '包含构建产物' },
] as const
const limits = [
  { key: 'daily', label: '每日保留（份）', min: 1, max: 365 },
  { key: 'weekly', label: '每周保留（份）', min: 0, max: 104 },
  { key: 'monthly', label: '每月保留（份）', min: 0, max: 120 },
] as const
</script>
