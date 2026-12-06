/**
 * 文件功能：资源库多选状态与批量归档/恢复/删除/导出操作，供 AssetsView 编排层复用。
 */
import { computed, ref, type Ref } from 'vue'

import {
  batchArchiveWorkspaceAssets,
  batchDeleteWorkspaceAssets,
  batchRestoreWorkspaceAssets,
  exportWorkspaceAssetPackage,
} from '@/api/assets'
import { getErrorMessage } from '@/api/http'
import type { AssetBatchOperationResponse, AssetResponse } from '@/types/api'
import { createConfirm, Message } from '@/utils/message'
import { downloadBlob } from '@/utils/zip-download'
import { isBackfillableAssetType, type AssetView } from '@/views/asset-view-options'

export interface AssetBatchFailureItem {
  assetId: number
  assetName: string
  detail: string
}

export interface AssetBatchFailureNotice {
  actionLabel: string
  succeededCount: number
  failedCount: number
  items: AssetBatchFailureItem[]
}

export interface AssetBatchSelectionOptions {
  workspaceId: Ref<number>
  activeView: Ref<AssetView>
  assets: Ref<AssetResponse[]>
  /** 批量操作成功后：关闭已成功操作资源的详情弹窗、刷新列表等。 */
  onAfterBatch?: (succeededAssetIds: number[]) => void | Promise<void>
}

/**
 * 资源多选与批量操作状态簇。
 * @param options 工作空间、当前状态视图、列表数据与副作用回调
 * @returns 选择状态、派生计算与批量动作
 */
export function useAssetBatchSelection(options: AssetBatchSelectionOptions) {
  const selectedAssetIds = ref<Set<number>>(new Set())
  const lastSelectedAssetId = ref<number | null>(null)
  const lastBatchFailures = ref<AssetBatchFailureNotice | null>(null)
  const batchOperating = ref(false)
  const batchExporting = ref(false)

  const selectedCount = computed(() => selectedAssetIds.value.size)
  const hasBatchSelection = computed(() => selectedCount.value > 0)
  const currentPageAssetIds = computed(() => options.assets.value.map(asset => asset.id))
  const allCurrentPageSelected = computed(() => (
    currentPageAssetIds.value.length > 0
    && currentPageAssetIds.value.every(assetId => selectedAssetIds.value.has(assetId))
  ))
  const selectedBackfillableAssets = computed(() => options.assets.value.filter(asset => (
    selectedAssetIds.value.has(asset.id)
    && asset.status === 'active'
    && !asset.history_kind
    && isBackfillableAssetType(asset.asset_type)
  )))
  const hasBackfillableBatchSelection = computed(() => selectedBackfillableAssets.value.length > 0)

  /**
   * 判断指定资源是否已处于勾选状态。
   */
  function isAssetSelected(assetId: number): boolean {
    return selectedAssetIds.value.has(assetId)
  }

  /**
   * 切换单个资源的勾选状态；支持按住 Shift 对当前页区间执行批量勾选/取消。
   * @param assetId 目标资源 ID
   * @param toggleOptions 可选修饰键状态
   */
  function toggleAssetSelection(assetId: number, toggleOptions?: { shiftKey?: boolean }): void {
    const next = new Set(selectedAssetIds.value)
    if (toggleOptions?.shiftKey && lastSelectedAssetId.value !== null) {
      const ids = currentPageAssetIds.value
      const anchorIndex = ids.indexOf(lastSelectedAssetId.value)
      const targetIndex = ids.indexOf(assetId)
      if (anchorIndex !== -1 && targetIndex !== -1) {
        const shouldSelect = !selectedAssetIds.value.has(assetId)
        const start = Math.min(anchorIndex, targetIndex)
        const end = Math.max(anchorIndex, targetIndex)
        for (let i = start; i <= end; i += 1) {
          const rangeId = ids[i]
          if (shouldSelect) {
            next.add(rangeId)
          } else {
            next.delete(rangeId)
          }
        }
        selectedAssetIds.value = next
        lastSelectedAssetId.value = next.size > 0 ? assetId : null
        return
      }
    }

    if (next.has(assetId)) {
      next.delete(assetId)
    } else {
      next.add(assetId)
    }
    selectedAssetIds.value = next
    lastSelectedAssetId.value = next.size > 0 ? assetId : null
  }

  /**
   * 全选或取消全选当前页资源。
   */
  function toggleCurrentPageSelection(): void {
    const next = new Set(selectedAssetIds.value)
    if (allCurrentPageSelected.value) {
      for (const assetId of currentPageAssetIds.value) {
        next.delete(assetId)
      }
    } else {
      for (const assetId of currentPageAssetIds.value) {
        next.add(assetId)
      }
    }
    selectedAssetIds.value = next
    lastSelectedAssetId.value = null
  }

  /**
   * 清空已选资源并重置连选锚点。
   */
  function clearBatchSelection(): void {
    selectedAssetIds.value = new Set()
    lastSelectedAssetId.value = null
  }

  /**
   * 关闭最近一次批量操作的部分失败明细面板。
   */
  function dismissBatchFailures(): void {
    lastBatchFailures.value = null
  }

  /**
   * 列表刷新后剔除当前页中已不存在的已选 ID。
   */
  function pruneBatchSelection(): void {
    const currentIds = new Set(currentPageAssetIds.value)
    selectedAssetIds.value = new Set([...selectedAssetIds.value].filter(assetId => currentIds.has(assetId)))
    if (lastSelectedAssetId.value !== null && !selectedAssetIds.value.has(lastSelectedAssetId.value)) {
      lastSelectedAssetId.value = null
    }
  }

  function showBatchOperationResult(result: AssetBatchOperationResponse, actionLabel: string): void {
    if (result.failed_count === 0) {
      Message.success(`已${actionLabel} ${result.succeeded_count} 个资源`)
      return
    }
    if (result.succeeded_count > 0) {
      Message.warning(`已${actionLabel} ${result.succeeded_count} 个资源，${result.failed_count} 个失败：${formatBatchFailure(result)}`)
      return
    }
    Message.error(`批量${actionLabel}失败：${formatBatchFailure(result)}`)
  }

  function formatBatchFailure(result: AssetBatchOperationResponse): string {
    return (result.failures ?? [])[0]?.detail || '请检查资源状态或引用关系'
  }

  /**
   * 执行需确认的批量操作：全部成功时自动清空选区；存在失败时保留仍在当前页的失败项并记录完整明细。
   */
  async function runBatchOperation(
    actionLabel: string,
    confirmMessage: string,
    confirmTitle: string,
    invoke: (assetIds: number[]) => Promise<AssetBatchOperationResponse>,
    runOptions?: {
      beforeGuard?: () => boolean
      dangerous?: boolean
      confirmLabel?: string
    },
  ): Promise<void> {
    const assetIds = [...selectedAssetIds.value]
    if (!Number.isFinite(options.workspaceId.value) || assetIds.length === 0) return
    if (runOptions?.beforeGuard && !runOptions.beforeGuard()) return
    const confirmed = await createConfirm(confirmMessage, confirmTitle, {
      dangerous: runOptions?.dangerous,
      confirmLabel: runOptions?.confirmLabel,
    })
    if (!confirmed) return

    const assetNameMap = new Map(options.assets.value.map(asset => [asset.id, asset.name]))
    batchOperating.value = true
    try {
      const result = await invoke(assetIds)
      showBatchOperationResult(result, actionLabel)

      const failureIds = new Set((result.failures || []).map(item => item.asset_id))
      const succeededIds = assetIds.filter(id => !failureIds.has(id))

      if (result.failed_count > 0) {
        lastBatchFailures.value = {
          actionLabel,
          succeededCount: result.succeeded_count,
          failedCount: result.failed_count,
          items: (result.failures || []).map(item => ({
            assetId: item.asset_id,
            assetName: assetNameMap.get(item.asset_id) || `#${item.asset_id}`,
            detail: item.detail || '请检查资源状态或引用关系',
          })),
        }
      } else {
        lastBatchFailures.value = null
      }

      await options.onAfterBatch?.(succeededIds)

      if (result.failed_count === 0) {
        clearBatchSelection()
      } else {
        const currentIds = new Set(currentPageAssetIds.value)
        selectedAssetIds.value = new Set(
          (result.failures || [])
            .map(item => item.asset_id)
            .filter(id => currentIds.has(id)),
        )
        lastSelectedAssetId.value = null
      }
    } catch (error) {
      Message.error(getErrorMessage(error, `批量${actionLabel}资源失败`))
    } finally {
      batchOperating.value = false
    }
  }

  /**
   * 批量归档当前选中资源（危险操作需确认）。
   */
  async function archiveSelectedAssets(): Promise<void> {
    await runBatchOperation(
      '归档',
      `确认归档选中的 ${selectedAssetIds.value.size} 个资源吗？归档后现有引用仍可用。`,
      '批量归档资源',
      ids => batchArchiveWorkspaceAssets(options.workspaceId.value, ids),
      {
        dangerous: true,
        confirmLabel: '确认归档',
      },
    )
  }

  /**
   * 批量恢复已归档资源。
   */
  async function restoreSelectedAssets(): Promise<void> {
    await runBatchOperation(
      '恢复',
      `确认恢复选中的 ${selectedAssetIds.value.size} 个归档资源吗？`,
      '批量恢复资源',
      ids => batchRestoreWorkspaceAssets(options.workspaceId.value, ids),
      {
        dangerous: false,
        confirmLabel: '确认恢复',
        beforeGuard: () => {
          if (options.activeView.value !== 'archived') {
            Message.warning('仅归档资源支持批量恢复')
            return false
          }
          return true
        },
      },
    )
  }

  /**
   * 批量永久删除归档/历史资源（危险操作需确认）。
   */
  async function deleteSelectedAssets(): Promise<void> {
    await runBatchOperation(
      '删除',
      `确认删除选中的 ${selectedAssetIds.value.size} 个资源吗？该操作只允许无引用的归档或历史资源。`,
      '批量删除资源',
      ids => batchDeleteWorkspaceAssets(options.workspaceId.value, ids),
      {
        dangerous: true,
        confirmLabel: '确认删除',
        beforeGuard: () => {
          if (options.activeView.value === 'active') {
            Message.warning('启用资源需要先归档后才能删除')
            return false
          }
          return true
        },
      },
    )
  }

  /**
   * 批量导出当前选中资源为离线 ZIP 包。
   */
  async function exportSelectedAssets(): Promise<void> {
    const assetIds = [...selectedAssetIds.value]
    if (!Number.isFinite(options.workspaceId.value) || assetIds.length === 0) return

    batchOperating.value = true
    batchExporting.value = true
    try {
      const { blob, filename } = await exportWorkspaceAssetPackage(options.workspaceId.value, assetIds)
      downloadBlob(blob, filename)
      Message.success(`已导出 ${assetIds.length} 个资源`)
    } catch (error) {
      Message.error(getErrorMessage(error, '批量导出资源失败'))
    } finally {
      batchExporting.value = false
      batchOperating.value = false
    }
  }

  return {
    selectedAssetIds,
    lastBatchFailures,
    batchOperating,
    batchExporting,
    selectedCount,
    hasBatchSelection,
    currentPageAssetIds,
    allCurrentPageSelected,
    selectedBackfillableAssets,
    hasBackfillableBatchSelection,
    isAssetSelected,
    toggleAssetSelection,
    toggleCurrentPageSelection,
    clearBatchSelection,
    dismissBatchFailures,
    pruneBatchSelection,
    archiveSelectedAssets,
    restoreSelectedAssets,
    deleteSelectedAssets,
    exportSelectedAssets,
    showBatchOperationResult,
  }
}
