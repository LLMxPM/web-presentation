<!-- 文件功能：渲染资源库网格卡片，支持悬停即选、多选态交互隔离、Shift 区间连选与详情快捷入口。 -->
<template>
  <article
    class="group relative cursor-pointer overflow-hidden rounded-lg border bg-surface transition-all hover:-translate-y-0.5 hover:border-accent-border hover:shadow-md"
    :class="[cardHighlightClass, batchSelecting ? 'select-none' : '']"
    @click="handleCardClick"
  >
    <div class="relative aspect-[16/10] bg-canvas">
      <div
        class="absolute left-2 top-2 z-10 inline-flex h-7 w-7 items-center justify-center rounded-md border border-border-strong bg-surface/95 shadow-sm transition-opacity"
        :class="checkboxVisibleClass"
        @click.capture="captureCheckboxShift"
        @click.stop
      >
        <UiCheckbox
          :model-value="selected"
          :aria-label="`选择资源 ${asset.name}`"
          @update:model-value="handleCheckboxUpdate"
        />
      </div>

      <img
        v-if="isImageFile(asset.original_name) && asset.url"
        :src="asset.url"
        class="h-full w-full object-contain"
        :class="asset.asset_type === 'icon' ? 'p-8' : 'p-2.5'"
        loading="lazy"
      />
      <PenTool v-else-if="asset.asset_type === 'drawio'" class="absolute left-1/2 top-1/2 h-8 w-8 -translate-x-1/2 -translate-y-1/2 text-warning" />
      <Workflow v-else-if="asset.asset_type === 'mermaid'" class="absolute left-1/2 top-1/2 h-8 w-8 -translate-x-1/2 -translate-y-1/2 text-cyan-500" />
      <BarChart3 v-else-if="asset.asset_type === 'chart'" class="absolute left-1/2 top-1/2 h-8 w-8 -translate-x-1/2 -translate-y-1/2 text-success" />
      <Sigma v-else-if="asset.asset_type === 'formula'" class="absolute left-1/2 top-1/2 h-8 w-8 -translate-x-1/2 -translate-y-1/2 text-ai" />
      <Video v-else-if="asset.asset_type === 'video'" class="absolute left-1/2 top-1/2 h-8 w-8 -translate-x-1/2 -translate-y-1/2 text-danger" />
      <Music v-else-if="asset.asset_type === 'audio'" class="absolute left-1/2 top-1/2 h-8 w-8 -translate-x-1/2 -translate-y-1/2 text-accent" />
      <Box v-else-if="asset.asset_type === 'model3d'" class="absolute left-1/2 top-1/2 h-8 w-8 -translate-x-1/2 -translate-y-1/2 text-ai-strong" />
      <FileText v-else class="absolute left-1/2 top-1/2 h-8 w-8 -translate-x-1/2 -translate-y-1/2 text-text-disabled" />

      <div
        v-if="!batchSelecting"
        class="absolute inset-0 flex items-center justify-center gap-2 bg-overlay/0 opacity-0 transition-all group-hover:bg-overlay/20 group-hover:opacity-100"
      >
        <UiIconButton
          label="打开详情"
          size="sm"
          variant="secondary"
          class="rounded-full shadow-sm"
          @click.stop="emit('open-detail', asset)"
        >
          <ZoomIn class="h-3.5 w-3.5" />
        </UiIconButton>
        <UiIconButton
          label="复制资源 name"
          size="sm"
          variant="secondary"
          class="rounded-full shadow-sm"
          @click.stop="emit('copy-name', asset)"
        >
          <Copy class="h-3.5 w-3.5" />
        </UiIconButton>
      </div>

      <div
        v-else
        class="absolute right-2 top-2 z-10 opacity-0 transition-opacity group-hover:opacity-100 group-focus-within:opacity-100"
      >
        <UiIconButton
          label="打开详情"
          size="sm"
          variant="secondary"
          title="打开资源详情"
          @click.stop="emit('open-detail', asset)"
        >
          <ZoomIn class="h-3.5 w-3.5" />
        </UiIconButton>
      </div>
    </div>

    <div class="space-y-1.5 p-2.5">
      <div class="flex items-center justify-between gap-2">
        <h3 class="truncate text-[13px] font-bold text-text">{{ asset.name }}</h3>
        <span class="shrink-0 rounded bg-surface-muted px-1.5 py-0.5 text-[10px] font-black uppercase text-text-muted">{{ asset.asset_type }}</span>
      </div>
      <div class="flex items-center justify-between gap-2 text-[10px] font-bold text-text-disabled">
        <span class="truncate font-mono">{{ asset.original_name }}</span>
        <span class="shrink-0">{{ statusBadgeText }}</span>
      </div>
    </div>
  </article>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import {
  BarChart3,
  Box,
  Copy,
  FileText,
  Music,
  PenTool,
  Sigma,
  Video,
  Workflow,
  ZoomIn,
} from '@lucide/vue'

import { UiCheckbox, UiIconButton } from '@/components/ui'
import type { AssetResponse } from '@/types/api'

const props = defineProps<{
  /** 当前展示的资源记录。 */
  asset: AssetResponse
  /** 是否处于批量选中状态。 */
  selected: boolean
  /** 列表当前是否处于多选态（已有至少 1 项被选中）。 */
  batchSelecting: boolean
  /** 该资源详情弹窗是否正在打开。 */
  detailOpen: boolean
  /** 卡片右下角展示的状态文本。 */
  statusBadgeText: string
}>()

const emit = defineEmits<{
  'toggle-select': [asset: AssetResponse, shiftKey: boolean]
  'open-detail': [asset: AssetResponse]
  'copy-name': [asset: AssetResponse]
}>()

const pendingShiftKey = ref(false)

const cardHighlightClass = computed(() => {
  if (props.selected) {
    return 'border-accent-border ring-2 ring-accent-muted bg-surface-selected/40'
  }
  if (!props.batchSelecting && props.detailOpen) {
    return 'border-accent-border ring-1 ring-accent-ring'
  }
  return 'border-border'
})

const checkboxVisibleClass = computed(() => (
  props.selected || props.batchSelecting
    ? 'opacity-100'
    : 'opacity-0 group-hover:opacity-100 group-focus-within:opacity-100'
))

/**
 * 捕获点击复选框包装层时的 Shift 修饰键，供随后触发的勾选变更事件使用。
 */
function captureCheckboxShift(event: MouseEvent): void {
  pendingShiftKey.value = event.shiftKey
}

/**
 * 处理复选框状态变更并消费捕获的 Shift 修饰键。
 */
function handleCheckboxUpdate(): void {
  const shiftKey = pendingShiftKey.value
  pendingShiftKey.value = false
  emit('toggle-select', props.asset, shiftKey)
}

/**
 * 处理卡片主体点击：多选态下切换勾选并支持 Shift 连选，常态下打开详情弹窗。
 */
function handleCardClick(event: MouseEvent): void {
  if (props.batchSelecting) {
    emit('toggle-select', props.asset, event.shiftKey)
    return
  }
  emit('open-detail', props.asset)
}

/**
 * 判断资源文件名是否为可直接预览的图片格式。
 */
function isImageFile(name: string): boolean {
  return /\.(jpeg|jpg|png|gif|webp|svg)$/i.test(name)
}
</script>
