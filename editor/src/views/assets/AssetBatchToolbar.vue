<!-- 文件功能：资源库固定批量操作工具栏，承载范围选择、常用与风险操作分组及部分失败明细提示。 -->
<template>
  <div class="space-y-2">
    <SelectionToolbar
      :visible="selectedCount > 0"
      :count="selectedCount"
      label="资源批量操作"
      clear-label="取消选择"
      clear-title="清空已选项并退出多选（Esc）"
      @clear="emit('clear')"
    >
      <UiButton
        variant="ghost"
        size="sm"
        :disabled="currentPageCount === 0"
        @click="emit('toggle-current-page')"
      >
        {{ allCurrentPageSelected ? '取消本页全选' : `全选本页 (${currentPageCount})` }}
      </UiButton>

      <span class="h-4 w-px shrink-0 bg-border" aria-hidden="true" />

      <UiButton
        variant="secondary"
        size="sm"
        :disabled="selectedCount === 0 || batchOperating"
        @click="emit('export')"
      >
        <Download class="h-3.5 w-3.5" />
        {{ batchExporting ? '导出中' : '导出' }}
      </UiButton>

      <UiButton
        v-if="activeView === 'active'"
        variant="ghost"
        size="sm"
        :disabled="backfillableCount === 0 || batchOperating || backfillRunning"
        :title="backfillableCount > 0 ? '重新计算选中资源比例' : '仅对 Image、Video、Draw.io、Formula、Mermaid 资源生效'"
        @click="emit('open-backfill')"
      >
        <Ruler class="h-3.5 w-3.5" />
        {{ backfillRunning ? '计算中' : (backfillableCount > 0 ? `重算比例 (${backfillableCount})` : '重算比例') }}
      </UiButton>

      <span class="h-4 w-px shrink-0 bg-border" aria-hidden="true" />

      <UiButton
        v-if="activeView === 'active'"
        variant="danger"
        size="sm"
        :disabled="selectedCount === 0 || batchOperating"
        @click="emit('archive')"
      >
        <Archive class="h-3.5 w-3.5" />
        归档
      </UiButton>

      <UiButton
        v-if="activeView === 'archived'"
        variant="ghost"
        size="sm"
        :disabled="selectedCount === 0 || batchOperating"
        @click="emit('restore')"
      >
        <RotateCcw class="h-3.5 w-3.5" />
        恢复
      </UiButton>

      <UiButton
        v-if="isWorkspaceOwner && activeView !== 'active'"
        variant="danger"
        size="sm"
        :disabled="selectedCount === 0 || batchOperating"
        @click="emit('delete')"
      >
        <Trash2 class="h-3.5 w-3.5" />
        删除
      </UiButton>
    </SelectionToolbar>

    <div
      v-if="lastBatchFailures"
      role="status"
      aria-live="polite"
      class="flex items-start gap-2 rounded-lg border border-warning-border bg-warning-muted px-3 py-2 text-xs text-warning-strong"
    >
      <AlertCircle class="mt-0.5 h-4 w-4 shrink-0" />
      <div class="min-w-0 flex-1 space-y-1">
        <p class="font-semibold">
          批量{{ lastBatchFailures.actionLabel }}部分失败：成功 {{ lastBatchFailures.succeededCount }} 项，失败 {{ lastBatchFailures.failedCount }} 项（已保留当前页失败项选择）。
        </p>
        <ul class="max-h-24 space-y-0.5 overflow-y-auto pr-1 text-[11px]">
          <li
            v-for="item in lastBatchFailures.items"
            :key="item.assetId"
            class="flex min-w-0 items-baseline gap-1.5"
          >
            <span class="shrink-0 font-semibold">{{ item.assetName }}：</span>
            <span class="min-w-0 break-all">{{ item.detail }}</span>
          </li>
        </ul>
      </div>
      <UiIconButton
        label="关闭失败明细"
        size="xs"
        variant="ghost"
        @click="emit('dismiss-failures')"
      >
        <X class="h-3.5 w-3.5" />
      </UiIconButton>
    </div>
  </div>
</template>

<script setup lang="ts">
import { useWorkspaceOwner } from '@/composables/useWorkspaceOwner'
import { AlertCircle, Archive, Download, RotateCcw, Ruler, Trash2, X } from '@lucide/vue'

import SelectionToolbar from '@/components/patterns/SelectionToolbar.vue'
import { UiButton, UiIconButton } from '@/components/ui'
import type { AssetView } from '@/views/asset-view-options'
import type { AssetBatchFailureNotice } from '@/views/assets/useAssetBatchSelection'

defineProps<{
  /** 当前已勾选资源总数。 */
  selectedCount: number
  /** 当前页可见资源数量。 */
  currentPageCount: number
  /** 当前页是否已全部选中。 */
  allCurrentPageSelected: boolean
  /** 当前列表状态视图。 */
  activeView: AssetView
  /** 当前选中的可重算比例资源数量。 */
  backfillableCount: number
  /** 是否有批量写操作正在执行。 */
  batchOperating: boolean
  /** 是否正在导出资源包。 */
  batchExporting: boolean
  /** 是否正在运行比例回填。 */
  backfillRunning: boolean
  /** 最近一次批量操作的部分失败明细。 */
  lastBatchFailures: AssetBatchFailureNotice | null
}>()

const emit = defineEmits<{
  'toggle-current-page': []
  export: []
  'open-backfill': []
  archive: []
  restore: []
  delete: []
  clear: []
  'dismiss-failures': []
}>()

const isWorkspaceOwner = useWorkspaceOwner()
</script>
