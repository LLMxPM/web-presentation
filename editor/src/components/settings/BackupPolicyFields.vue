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
  <UiRadioGroup :model-value="draft.mode ?? 'independent'" orientation="horizontal"
    :options="[{ label: '独立备份', value: 'independent' }, { label: '轻量回滚点', value: 'lightweight' }]"
    @update:model-value="draft.mode = $event === 'lightweight' ? 'lightweight' : 'independent'" />
  <p v-if="draft.mode === 'lightweight'" class="text-xs text-warning-strong">
    只保存业务数据库、必要密钥和文件引用。请自行保护对象存储。自动清理可能使最后一份自动独立备份过期。
  </p>
  <p v-else class="text-xs text-text-muted">包含数据库、业务密钥、素材和 AI 附件。需要时可在高级设置中加入截图和构建产物。</p>
  <details :open="!compact" class="space-y-3">
    <summary class="cursor-pointer text-sm text-text-secondary">高级设置 · 备份范围与保留份数</summary>
    <div v-if="draft.mode !== 'lightweight'" class="flex flex-wrap gap-x-6 gap-y-3">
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
    <p class="text-xs leading-5 text-text-muted">两类自动备份统一保留各周期最新一份，重合的只存一次。手动备份需自行删除。</p>
  </details>
</template>

<script setup lang="ts">
import { UiCheckbox, UiFormField, UiRadioGroup, UiInput } from '@/components/ui'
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
