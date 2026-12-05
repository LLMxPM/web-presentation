<!-- 文件功能：为图片理解与图片生成工具提供稳定的输入缩略图、进度和结果画廊回显。 -->
<template>
  <details
    data-testid="visual-tool-card"
    class="visual-tool-details rounded-ui-md border border-border bg-surface-hover"
    :open="isExpanded"
  >
    <summary
      class="flex min-h-control-sm cursor-pointer select-none items-center gap-1.5 px-2 text-xs font-medium text-text-muted transition-colors hover:text-text focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-border-focus"
      @click="handleSummaryClick"
    >
      <ChevronRight class="visual-tool-chevron h-3 w-3 shrink-0 transition" />
      <span class="min-w-0 flex-1 truncate">{{ isAnalysis ? '图片理解' : '图片生成' }}</span>
      <UiBadge :tone="statusTone" size="sm">{{ statusText }}</UiBadge>
    </summary>

    <div class="space-y-2 border-t border-border bg-surface px-2 py-2">
      <p v-if="detailLabel" class="text-xs text-text-muted">{{ detailLabel }}</p>
      <div v-if="analysisPreviewAttachments.length" class="flex max-h-20 flex-wrap gap-1.5 overflow-y-auto">
        <button
          v-for="attachment in analysisPreviewAttachments"
          :key="attachment.id"
          type="button"
          class="h-16 w-16 shrink-0 overflow-hidden rounded-ui-md border border-border bg-surface transition hover:border-border-strong focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-border-focus"
          :aria-label="`预览图片 ${attachment.original_name}`"
          @click="openImagePreview(attachment)"
        >
          <img :src="attachment.url" :alt="attachment.original_name" class="h-full w-full object-cover">
        </button>
      </div>

      <p v-if="summary" class="text-xs leading-5 text-text-secondary">{{ summary }}</p>
      <div v-if="!isAnalysis && visibleOutputAttachments.length" class="grid grid-cols-2 gap-2">
        <button
          v-for="attachment in visibleOutputAttachments"
          :key="attachment.id"
          type="button"
          class="group min-w-0 overflow-hidden rounded-ui-md border border-border bg-surface text-left transition hover:border-border-strong focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-border-focus"
          :aria-label="`预览图片 ${attachment.original_name}`"
          @click="openImagePreview(attachment)"
        >
          <img :src="attachment.url" :alt="attachment.original_name" class="h-32 max-h-32 w-full object-cover transition group-hover:scale-[1.02]">
          <p class="truncate px-2 py-1 text-xs font-medium text-text-secondary">{{ attachment.original_name }}</p>
        </button>
      </div>
      <div v-if="!isAnalysis && outputAssets.length" class="flex flex-wrap gap-1">
        <UiBadge v-for="asset in outputAssets" :key="asset.id" tone="success" size="sm">{{ asset.name }}</UiBadge>
      </div>
      <div v-if="!isAnalysis && deletedOutputAttachments.length" class="flex flex-wrap gap-1">
        <UiBadge tone="warning" size="sm">{{ deletedAssetStatusText }}</UiBadge>
      </div>

      <div class="flex items-center justify-between gap-2 border-t border-border pt-1.5">
        <UiButton variant="ghost" size="xs" @click="$emit('openDetail')">查看工具详情</UiButton>
        <UiButton v-if="!isAnalysis && outputAssets.length" variant="ghost" size="xs" @click="openAssetLibrary">
          已保存到资源库 →
        </UiButton>
      </div>
    </div>
  </details>

  <AgentImagePreviewDialog
    :open="!!previewAttachment"
    :attachment="previewAttachment"
    :promote-attachment="promoteAttachment"
    @update:open="handlePreviewVisibleChange"
  />
</template>

<script setup lang="ts">
import { ChevronRight } from '@lucide/vue'
import { computed, nextTick, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import AgentImagePreviewDialog from '@/components/agent/AgentImagePreviewDialog.vue'
import type { ToolCallDetail } from '@/components/agent/agent-conversation-panel'
import { UiBadge, UiButton } from '@/components/ui'

const props = withDefaults(defineProps<{
  tool: ToolCallDetail
  /** 保存为资源的执行入口，透传给统一图片预览弹窗；未提供时隐藏保存交互。 */
  promoteAttachment?: ((attachmentId: number) => Promise<boolean>) | null
}>(), {
  promoteAttachment: null,
})
defineEmits<{ openDetail: [] }>()

const route = useRoute()
const router = useRouter()
type VisualAttachment = ToolCallDetail['outputAttachments'][number]
const previewAttachment = ref<VisualAttachment | null>(null)
const expansionOverride = ref<boolean | null>(null)
const isAnalysis = computed(() => props.tool.toolName === 'analyze_visuals')
const isExpanded = computed(() => expansionOverride.value ?? props.tool.status !== 'completed')
const visibleOutputAttachments = computed(() => (
  props.tool.status === 'error' && !isAnalysis.value ? [] : props.tool.outputAttachments
))
const input = computed<Record<string, unknown>>(() => isRecord(props.tool.inputPayload) ? props.tool.inputPayload : {})
const output = computed<Record<string, unknown>>(() => isRecord(props.tool.outputPayload) ? props.tool.outputPayload : {})
const detailLabel = computed(() => {
  if (isAnalysis.value) {
    const analysisType = String(input.value.analysis_type || '')
    return analysisType ? (analysisTypeLabels[analysisType] || '图片分析') : ''
  }
  return input.value.operation === 'edit' ? '编辑图片' : ''
})
const analysisPreviewAttachments = computed(() => {
  if (!isAnalysis.value) return []
  const byId = new Map<number, (typeof props.tool.inputAttachments)[number]>()
  for (const attachment of [...props.tool.inputAttachments, ...props.tool.outputAttachments]) {
    byId.set(attachment.id, attachment)
  }
  return [...byId.values()]
})
const promotedOutputAttachments = computed(() => visibleOutputAttachments.value.filter(item => (
  item.promotion_status === 'promoted'
  && typeof item.promoted_asset_id === 'number'
  && Number.isFinite(item.promoted_asset_id)
)))
const deletedOutputAttachments = computed(() => (
  visibleOutputAttachments.value.filter(item => item.promotion_status === 'deleted')
))
const outputAssets = computed(() => {
  if (props.tool.status === 'error') {
    return []
  }
  const assetsById = new Map<number, { id: number, name: string }>()
  if (Array.isArray(output.value.assets)) {
    for (const item of output.value.assets) {
      if (isRecord(item) && typeof item.id === 'number' && typeof item.name === 'string') {
        assetsById.set(item.id, { id: item.id, name: item.name })
      }
    }
  }
  const assets = new Map<number, { id: number, name: string }>()
  for (const attachment of promotedOutputAttachments.value) {
    const assetId = Number(attachment.promoted_asset_id)
    assets.set(assetId, assetsById.get(assetId) ?? {
      id: assetId,
      name: assetNameFromAttachment(attachment.original_name),
    })
  }
  // 实时事件可能先带回工具输出的 assets、后补齐附件的晋级/删除信息。
  // 附件摘要尚无任何落库结论时，以工具结果自身声明的 assets 兜底，
  // 避免终态文案说「已保存」而卡片没有资源入口；一旦附件给出明确结论，则完全以附件为准。
  const hasAttachmentVerdict = promotedOutputAttachments.value.length > 0 || deletedOutputAttachments.value.length > 0
  if (!hasAttachmentVerdict) {
    for (const asset of assetsById.values()) {
      if (!assets.has(asset.id)) {
        assets.set(asset.id, asset)
      }
    }
  }
  return [...assets.values()]
})
const deletedAssetStatusText = computed(() => (
  deletedOutputAttachments.value.length === 1
    ? '资源库副本已删除'
    : `${deletedOutputAttachments.value.length} 个资源库副本已删除`
))
const summary = computed(() => {
  if (isAnalysis.value) return String(output.value.summary || props.tool.message || '')
  const generatedCount = visibleOutputAttachments.value.length
  const deletedCount = deletedOutputAttachments.value.length
  if (generatedCount && deletedCount === generatedCount) {
    return `已生成 ${generatedCount} 张图片；资源库副本已删除，会话原图仍保留。`
  }
  if (outputAssets.value.length && deletedCount) {
    return `已生成 ${generatedCount} 张图片；${outputAssets.value.length} 个资源仍在资源库，${deletedCount} 个副本已删除。`
  }
  if (outputAssets.value.length) return `已生成 ${generatedCount} 张图片，并创建工作空间资源。`
  return props.tool.progress?.message || props.tool.message || ''
})
const statusText = computed(() => {
  if (props.tool.status === 'retry_required') return '参数重试'
  if (props.tool.status === 'interrupted') return '执行结果未知'
  if (props.tool.status === 'error') return '失败'
  if (props.tool.status === 'completed') return '已完成'
  return phaseLabels[String(props.tool.progress?.phase || 'running')] || '处理中'
})
const statusTone = computed(() => {
  if (props.tool.status === 'interrupted' || props.tool.status === 'retry_required') return 'warning' as const
  if (props.tool.status === 'error') return 'danger' as const
  if (props.tool.status === 'completed') return 'success' as const
  return 'info' as const
})
const phaseLabels: Record<string, string> = {
  queued: '排队中',
  running: '生成中',
  saving: '保存中',
  completed: '已完成',
  error: '失败',
}
const analysisTypeLabels: Record<string, string> = {
  general: '通用分析',
  ocr: '文字识别',
  layout: '布局分析',
  comparison: '图片对比',
  presentation_fit: '演示适配分析',
}

watch(
  () => props.tool.id,
  () => {
    expansionOverride.value = null
  },
)

/**
 * 在原生 details 完成默认切换后保存用户选择，避免工具状态变化时折叠用户正在查看的结果。
 */
function handleSummaryClick(event: MouseEvent) {
  const summary = event.currentTarget
  if (!(summary instanceof HTMLElement)) {
    return
  }
  void nextTick(() => {
    const details = summary.parentElement
    if (details instanceof HTMLDetailsElement) {
      expansionOverride.value = details.open
    }
  })
}

/**
 * 从附件原始文件名生成资源名称兜底，仅在实时事件暂未带回 assets 时使用。
 */
function assetNameFromAttachment(originalName: string) {
  return originalName.replace(/\.[^.]+$/, '') || originalName
}

/** 在当前页面的统一沉浸式预览层中查看工具图片。 */
function openImagePreview(attachment: VisualAttachment) {
  previewAttachment.value = attachment
}

/** 响应预览层遮罩和 Esc 关闭，并保留受控弹窗状态。 */
function handlePreviewVisibleChange(open: boolean) {
  if (!open) {
    previewAttachment.value = null
  }
}

/** 跳转当前工作空间资源库；缺少路由参数时保留在对话并由详情兜底。 */
function openAssetLibrary() {
  const workspaceId = Number(route.params.workspaceId)
  if (Number.isFinite(workspaceId) && workspaceId > 0) {
    void router.push({ name: 'assets', params: { workspaceId } })
  }
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return Boolean(value && typeof value === 'object' && !Array.isArray(value))
}
</script>

<style scoped>
.visual-tool-details > summary {
  list-style: none;
}

.visual-tool-details > summary::-webkit-details-marker {
  display: none;
}

.visual-tool-details[open] .visual-tool-chevron {
  transform: rotate(90deg);
}
</style>
