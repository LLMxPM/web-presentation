/**
 * 文件功能：资源详情弹窗状态与单资源维护动作（元数据/内容/引用/替换/归档恢复删除）。
 */
import { computed, reactive, ref, type Ref } from 'vue'
import { useRouter } from 'vue-router'

import {
  archiveWorkspaceAsset,
  createAssetRenderHintBackfillJobs,
  deleteWorkspaceAsset,
  getWorkspaceAssetContent,
  previewWorkspaceAssetReferences,
  replaceWorkspaceAssetFile,
  restoreWorkspaceAsset,
  updateWorkspaceAsset,
  updateWorkspaceAssetContent,
  waitForAssetRenderHintBackfillJobGroup,
} from '@/api/assets'
import { releasePreviewArtifact } from '@/api/preview'
import { getErrorMessage } from '@/api/http'
import { ASSET_UPLOAD_ACCEPT, getAcceptedAssetExtensionText, isAcceptedAssetFile } from '@/components/project/asset-manager'
import type {
  AssetReferenceSummary,
  AssetResponse,
} from '@/types/api'
import { createConfirm, Message } from '@/utils/message'
import { formatDateTimeInAppTimezone } from '@/utils/timezone'
import {
  buildPageDetailPath,
  buildProjectPagesPath,
  buildWorkspaceComponentsPath,
  buildWorkspaceThemesPath,
} from '@/utils/workspace-routes'
import {
  REFERENCE_GROUP_LABELS,
  isBackfillableAssetType,
  type AssetReferenceItem,
  type AssetView,
  type DetailTab,
} from '@/views/asset-view-options'
import { summarizeModelAnimations } from './model3d-summary'

export interface AssetDetailOptions {
  workspaceId: Ref<number>
  activeView: Ref<AssetView>
  page: Ref<number>
  /** 列表刷新（详情保存/归档后）。 */
  onRefresh: () => Promise<void>
  onRefreshWithPageFallback: () => Promise<void>
  onRefreshTags: () => Promise<void>
  /** 列表最新资源，用于回填后同步详情。 */
  assets: Ref<AssetResponse[]>
  /** 比例回填进行中（按钮禁用）。 */
  backfillRunning: Ref<boolean>
}

/**
 * 资源详情状态簇与单资源操作。
 */
export function useAssetDetail(options: AssetDetailOptions) {
  const router = useRouter()
  const detailAsset = ref<AssetResponse | null>(null)
  const selectedAsset = ref<AssetResponse | null>(null)
  const detailTab = ref<DetailTab>('basic')
  const contentDraft = ref('')
  const originalContent = ref('')
  const referenceSummary = ref<AssetReferenceSummary | null>(null)
  const referencesLoading = ref(false)
  const referencesLoadError = ref<string | null>(null)
  const activePreviewArtifactId = ref('')
  const previewPaused = ref(false)
  const releasingBindingKey = ref<string | null>(null)
  const saving = ref(false)
  const replacingAsset = ref<AssetResponse | null>(null)
  const replaceFileInput = ref<HTMLInputElement | null>(null)
  const editForm = reactive({
    name: '',
    original_name: '',
    description: '',
    approx_aspect_ratio: '',
  })
  const editTagsText = ref('')
  const originalApproxAspectRatioText = ref('')

  const canSaveContent = computed(() => (
    Boolean(detailAsset.value?.content_editable)
    && detailAsset.value?.status === 'active'
    && !detailAsset.value?.history_kind
    && contentDraft.value.trim() !== ''
    && contentDraft.value !== originalContent.value
  ))

  const referenceItems = computed<AssetReferenceItem[]>(() => {
    return (referenceSummary.value?.references ?? []).map(item => ({
      kind: String(item.kind || ''),
      id: Number(item.id),
      component_id: item.component_id == null ? undefined : Number(item.component_id),
      name: item.name == null ? undefined : String(item.name),
      version_no: item.version_no == null ? undefined : Number(item.version_no),
      project_id: item.project_id == null ? null : Number(item.project_id),
      project_name: item.project_name == null ? null : String(item.project_name),
      page_status: item.page_status == null ? null : String(item.page_status),
      cue_key: item.cue_key == null ? null : String(item.cue_key),
      owner_kind: item.owner_kind == null ? null : String(item.owner_kind),
      owner_key: item.owner_key == null ? null : String(item.owner_key),
      expires_at: item.expires_at == null ? null : String(item.expires_at),
    }))
  })

  const referenceGroups = computed(() => {
    return Object.entries(REFERENCE_GROUP_LABELS)
      .map(([kind, label]) => ({
        kind,
        label,
        items: referenceItems.value.filter(item => item.kind === kind),
      }))
      .filter(group => group.items.length > 0)
  })

  const referenceCountText = computed(() => {
    if (referencesLoading.value) return '检查中'
    if (referencesLoadError.value) return '检查失败'
    if (!referenceSummary.value) return '0'
    return String(referenceSummary.value.total_count ?? referenceSummary.value.references?.length ?? 0)
  })

  const referenceSummaryText = computed(() => {
    const summary = referenceSummary.value
    if (!summary) return ''
    const countByKind: Record<string, number> = {
      page: summary.page_count ?? 0,
      component: summary.component_count ?? 0,
      component_version: summary.component_version_count ?? 0,
      theme: summary.theme_count ?? 0,
      font: summary.font_count ?? 0,
      project_audio_cue: summary.project_audio_cue_count ?? 0,
      project_build_extra_asset: summary.project_build_extra_asset_count ?? 0,
      active_binding: summary.active_binding_count ?? 0,
    }
    const parts = Object.entries(REFERENCE_GROUP_LABELS)
      .map(([kind, label]) => {
        const count = countByKind[kind] ?? 0
        return count > 0 ? `${label} ${count}` : null
      })
      .filter((item): item is string => Boolean(item))
    return parts.length > 0 ? `${parts.join('，')}。` : ''
  })

  /**
   * 三维资源（model3d）分析摘要；非三维资源或缺少摘要时返回 null。
   */
  const model3dSummary = computed(() => {
    const analysis = detailAsset.value?.analysis_metadata
    const payload = analysis?.kind === 'model3d' ? analysis.model3d : null
    if (!payload) return null
    const sceneCount = payload.scene_count ?? 0
    const animationSummary = summarizeModelAnimations(payload.animations, payload.animation_analysis_version)
    return {
      scenes: `${sceneCount} 个场景${payload.default_scene_index == null ? '' : `，默认场景 #${payload.default_scene_index}`}`,
      cameras: payload.cameras?.length
        ? payload.cameras.map(item => `#${item.index}${item.name ? ` ${item.name}` : ''}（${item.type === 'orthographic' ? '正交' : '透视'}）`).join('、')
        : '无源相机（自动取景）',
      animations: animationSummary.text,
      animationAnalyzed: animationSummary.analyzed,
      animationDetails: animationSummary.details,
      extensionsRequired: payload.extensions_required?.length ? payload.extensions_required.join('、') : '无必需扩展',
      validationProfile: payload.validation_profile || '',
      warnings: payload.warnings ?? [],
    }
  })

  const activeReplaceAccept = computed(() => {
    const assetType = replacingAsset.value?.asset_type || detailAsset.value?.asset_type
    return assetType ? ASSET_UPLOAD_ACCEPT[assetType] : ''
  })

  const canRecalculateDetailAspectRatio = computed(() => {
    const asset = detailAsset.value
    return Boolean(
      asset
      && asset.status === 'active'
      && !asset.history_kind
      && isBackfillableAssetType(asset.asset_type)
      && (!asset.approx_aspect_ratio || asset.aspect_ratio_source === 'auto')
    )
  })

  function syncEditForm(asset: AssetResponse): void {
    editForm.name = asset.name
    editForm.original_name = asset.original_name
    editForm.description = asset.description ?? ''
    editForm.approx_aspect_ratio = asset.approx_aspect_ratio ?? ''
    originalApproxAspectRatioText.value = editForm.approx_aspect_ratio
    editTagsText.value = (asset.tags ?? []).join(', ')
  }

  async function openAssetDetail(asset: AssetResponse): Promise<void> {
    selectedAsset.value = asset
    detailAsset.value = asset
    detailTab.value = 'basic'
    syncEditForm(asset)
    referenceSummary.value = null
    referencesLoadError.value = null
    activePreviewArtifactId.value = ''
    previewPaused.value = false
    releasingBindingKey.value = null
    contentDraft.value = ''
    originalContent.value = ''
    await Promise.all([loadContent(), loadReferences()])
  }

  function handlePreviewArtifactChange(artifactId: string): void {
    activePreviewArtifactId.value = artifactId
  }

  function resumeDetailPreview(): void {
    previewPaused.value = false
  }

  async function releaseOwnPreviewArtifact(): Promise<void> {
    const targetArtifactId = activePreviewArtifactId.value
    previewPaused.value = true
    activePreviewArtifactId.value = ''
    if (!targetArtifactId) return
    try {
      await releasePreviewArtifact(targetArtifactId)
    } catch {
      // 忽略自有预览释放异常，由后续后端删除校验兜底。
    }
  }

  function closeAssetDetail(): void {
    const targetArtifactId = activePreviewArtifactId.value
    activePreviewArtifactId.value = ''
    previewPaused.value = false
    detailAsset.value = null
    if (targetArtifactId) {
      void releasePreviewArtifact(targetArtifactId).catch(() => undefined)
    }
  }

  function handleDetailDialogVisibleChange(value: boolean): void {
    if (!value) {
      closeAssetDetail()
    }
  }

  async function loadContent(): Promise<void> {
    const asset = detailAsset.value
    if (!Number.isFinite(options.workspaceId.value) || !asset?.content_editable) return
    try {
      const result = await getWorkspaceAssetContent(options.workspaceId.value, asset.id)
      contentDraft.value = result.content
      originalContent.value = result.content
    } catch (error) {
      Message.error(getErrorMessage(error, '读取资源内容失败'))
    }
  }

  async function loadReferences(): Promise<boolean> {
    const asset = detailAsset.value || selectedAsset.value
    if (!Number.isFinite(options.workspaceId.value) || !asset) return false
    referencesLoading.value = true
    referencesLoadError.value = null
    try {
      referenceSummary.value = await previewWorkspaceAssetReferences(options.workspaceId.value, asset.id)
      return true
    } catch (error) {
      referenceSummary.value = null
      const errorMessage = getErrorMessage(error, '读取引用关系失败')
      referencesLoadError.value = errorMessage
      Message.error(errorMessage)
      return false
    } finally {
      referencesLoading.value = false
    }
  }

  function normalizeTags(value: string): string[] {
    return value.split(/[,，]/).map(item => item.trim()).filter(Boolean)
  }

  function normalizeAspectRatioText(value: string): string {
    return value.trim()
  }

  function buildAspectRatioUpdateValue(): string | null | undefined {
    const nextValue = normalizeAspectRatioText(editForm.approx_aspect_ratio)
    const previousValue = normalizeAspectRatioText(originalApproxAspectRatioText.value)
    if (nextValue === previousValue) return undefined
    return nextValue || null
  }

  async function saveAssetMetadata(): Promise<void> {
    if (!Number.isFinite(options.workspaceId.value) || !detailAsset.value) return
    if (!editForm.name.trim() || !editForm.original_name.trim()) {
      Message.error('资源 name 和展示文件名不能为空')
      return
    }
    saving.value = true
    try {
      const approxAspectRatio = buildAspectRatioUpdateValue()
      const updated = await updateWorkspaceAsset(
        options.workspaceId.value,
        detailAsset.value.id,
        editForm.name.trim(),
        editForm.original_name.trim(),
        normalizeTags(editTagsText.value),
        editForm.description.trim() || null,
        approxAspectRatio,
        detailAsset.value.revision,
      )
      Message.success('资源信息已保存')
      detailAsset.value = updated
      selectedAsset.value = updated
      syncEditForm(updated)
      await Promise.all([options.onRefresh(), options.onRefreshTags()])
    } catch (error) {
      Message.error(getErrorMessage(error, '保存资源信息失败'))
    } finally {
      saving.value = false
    }
  }

  async function saveContent(): Promise<void> {
    if (!Number.isFinite(options.workspaceId.value) || !detailAsset.value || !canSaveContent.value) return
    saving.value = true
    try {
      const updated = await updateWorkspaceAssetContent(options.workspaceId.value, detailAsset.value.id, {
        expected_revision: detailAsset.value.revision,
        content: contentDraft.value,
        change_note: '资源库页面写入内容',
      })
      Message.success('资源内容已写入，写入前副本已自动归档')
      detailAsset.value = updated
      selectedAsset.value = updated
      originalContent.value = contentDraft.value
      await options.onRefresh()
    } catch (error) {
      Message.error(getErrorMessage(error, '写入资源内容失败'))
    } finally {
      saving.value = false
    }
  }

  async function archiveDetailAsset(): Promise<void> {
    const asset = detailAsset.value || selectedAsset.value
    if (!Number.isFinite(options.workspaceId.value) || !asset) return
    try {
      await archiveWorkspaceAsset(options.workspaceId.value, asset.id)
      Message.success('资源已归档，现有引用仍可用')
      closeAssetDetail()
      await options.onRefresh()
    } catch (error) {
      Message.error(getErrorMessage(error, '归档资源失败'))
    }
  }

  async function restoreDetailAsset(): Promise<void> {
    const asset = detailAsset.value || selectedAsset.value
    if (!Number.isFinite(options.workspaceId.value) || !asset) return
    try {
      const restored = await restoreWorkspaceAsset(options.workspaceId.value, asset.id)
      Message.success('资源已恢复')
      options.activeView.value = 'active'
      options.page.value = 1
      await options.onRefresh()
      await openAssetDetail(restored)
    } catch (error) {
      Message.error(getErrorMessage(error, '恢复资源失败'))
    }
  }

  async function deleteDetailAsset(): Promise<void> {
    const asset = detailAsset.value || selectedAsset.value
    if (!Number.isFinite(options.workspaceId.value) || !asset) return
    const loaded = await loadReferences()
    if (!loaded || !referenceSummary.value) {
      return
    }
    const ownPreviewId = activePreviewArtifactId.value
    const blockingReasons = referenceSummary.value.blocking_reasons ?? []
    const activeBindingItems = referenceItems.value.filter(item => item.kind === 'active_binding')
    const onlyOwnPreviewBlocking = Boolean(
      ownPreviewId
      && !referenceSummary.value.can_delete
      && blockingReasons.length > 0
      && blockingReasons.every(reason => reason.kind === 'active_binding')
      && activeBindingItems.length > 0
      && activeBindingItems.every(item => item.owner_kind === 'preview_artifact' && item.owner_key === ownPreviewId),
    )

    if (!referenceSummary.value.can_delete && !onlyOwnPreviewBlocking) {
      const reasons = blockingReasons
        .map(item => item.message)
        .filter(Boolean)
      Message.error(reasons.length > 0 ? `资源无法删除：${reasons.join('、')}` : '资源仍存在引用或占用，不能删除')
      return
    }
    const confirmText = onlyOwnPreviewBlocking
      ? `确认释放当前预览快照并删除资源「${asset.name}」吗？该操作只允许无引用归档资源。`
      : `确认删除资源「${asset.name}」吗？该操作只允许无引用归档资源。`
    const confirmed = await createConfirm(confirmText, '删除资源')
    if (!confirmed) return
    if (onlyOwnPreviewBlocking) {
      await releaseOwnPreviewArtifact()
    }
    try {
      await deleteWorkspaceAsset(options.workspaceId.value, asset.id)
      Message.success('资源已删除')
      closeAssetDetail()
      selectedAsset.value = null
      await options.onRefreshWithPageFallback()
    } catch (error) {
      Message.error(getErrorMessage(error, '删除资源失败'))
    }
  }

  function triggerReplace(asset: AssetResponse): void {
    replacingAsset.value = asset
    replaceFileInput.value?.click()
  }

  async function handleReplaceFileChange(event: Event): Promise<void> {
    const target = event.target as HTMLInputElement
    const file = target.files?.[0]
    const asset = replacingAsset.value
    if (!file || !asset || !Number.isFinite(options.workspaceId.value)) {
      target.value = ''
      replacingAsset.value = null
      return
    }
    if (!isAcceptedAssetFile(file, asset.asset_type)) {
      Message.warning(`${asset.asset_type}资源仅支持 ${getAcceptedAssetExtensionText(asset.asset_type)} 文件。`)
      target.value = ''
      replacingAsset.value = null
      return
    }
    const confirmed = await createConfirm(`确认用 "${file.name}" 替换资源 "${asset.name}" 当前文件吗？`, '替换资源文件')
    if (!confirmed) {
      target.value = ''
      replacingAsset.value = null
      return
    }
    // 三维资源必须携带版本基线：以当前详情快照的 hash 提交，冲突时后端拒绝而不是静默覆盖。
    // 快照异常缺失 hash 时前置拦截，避免发出不带基线的请求被后端 422 后陷入刷新重试循环。
    const expectedFileHash = asset.file_hash || undefined
    if (asset.asset_type === 'model3d' && !expectedFileHash) {
      Message.error('三维资源缺少版本基线（file_hash），请刷新资源列表后重试；若仍缺失请联系管理员。')
      target.value = ''
      replacingAsset.value = null
      return
    }
    try {
      const updated = await replaceWorkspaceAssetFile(options.workspaceId.value, asset.id, file, expectedFileHash)
      Message.success('资源文件已替换')
      detailAsset.value = updated
      selectedAsset.value = updated
      await options.onRefresh()
    } catch (error) {
      if (isReplaceBaselineMissing(error)) {
        Message.error('三维资源缺少版本基线，请刷新资源列表后重试；若仍缺失请联系管理员。')
        await options.onRefresh()
        syncDetailAssetAfterRefresh()
      } else if (isReplaceVersionConflict(error)) {
        Message.warning('资源已被其他操作更新，已为你刷新最新文件信息；请确认后重新提交替换。')
        await options.onRefresh()
        syncDetailAssetAfterRefresh()
      } else {
        Message.error(getErrorMessage(error, '替换资源文件失败'))
      }
    } finally {
      target.value = ''
      replacingAsset.value = null
    }
  }

  /**
   * 判断替换失败是否属于三维基线缺失（422 MODEL3D_REPLACE_BASELINE_REQUIRED）。
   * 与版本冲突分开处理：缺失基线重试同样会失败，不能引导用户进入刷新重试循环。
   * @param error 接口异常
   * @returns 是否基线缺失
   */
  function isReplaceBaselineMissing(error: unknown): boolean {
    const responseData = (error as { response?: { data?: { code?: string } } } | null)?.response?.data
    return String(responseData?.code || '') === 'MODEL3D_REPLACE_BASELINE_REQUIRED'
  }

  /**
   * 判断替换失败是否属于版本基线冲突（并发更新）。
   * @param error 接口异常
   * @returns 是否版本相关冲突
   */
  function isReplaceVersionConflict(error: unknown): boolean {
    const responseData = (error as { response?: { data?: { code?: string } } } | null)?.response?.data
    const code = String(responseData?.code || '')
    return code === 'ASSET_VERSION_CONFLICT'
  }

  /**
   * 详情资源在外部刷新后用列表中的最新快照同步当前详情，避免展示过期 hash。
   */
  function syncDetailAssetAfterRefresh(): void {
    const currentId = detailAsset.value?.id
    if (currentId == null) return
    const refreshed = options.assets.value.find(candidate => candidate.id === currentId)
    if (refreshed) {
      detailAsset.value = refreshed
      selectedAsset.value = refreshed
    }
  }

  async function recalculateDetailAssetAspectRatio(): Promise<void> {
    const asset = detailAsset.value
    if (!Number.isFinite(options.workspaceId.value) || !asset || !isBackfillableAssetType(asset.asset_type)) return
    options.backfillRunning.value = true
    try {
      let group = await createAssetRenderHintBackfillJobs(options.workspaceId.value, {
        asset_types: [asset.asset_type],
        asset_ids: [asset.id],
        mode: 'apply',
        overwrite_manual: false,
      })
      if (group.requested_count > 0) {
        group = await waitForAssetRenderHintBackfillJobGroup(group.job_group_id)
      }
      Message.success(`资源比例完成：可更新 ${group.succeeded_count} 个`)
      await options.onRefresh()
      syncDetailAssetAfterBackfill()
    } catch (error) {
      Message.error(getErrorMessage(error, '重新计算资源比例失败。'))
    } finally {
      options.backfillRunning.value = false
    }
  }

  function syncDetailAssetAfterBackfill(): void {
    if (!detailAsset.value) return
    const refreshed = options.assets.value.find(asset => asset.id === detailAsset.value?.id)
    if (refreshed) {
      detailAsset.value = refreshed
      selectedAsset.value = refreshed
      syncEditForm(refreshed)
    }
  }

  function closeDetailIfSelected(assetIds: number[]): void {
    if (detailAsset.value && assetIds.includes(detailAsset.value.id)) {
      closeAssetDetail()
    }
    if (selectedAsset.value && assetIds.includes(selectedAsset.value.id)) {
      selectedAsset.value = null
    }
  }

  function resolveAssetStatusBadgeText(asset: AssetResponse): string {
    if (asset.history_kind === 'missing_confirmed') return '历史文件已确认放弃'
    if (asset.history_kind) return '历史副本'
    return asset.status === 'archived' ? '已归档' : '启用'
  }

  function canEditAssetAspectRatio(asset: AssetResponse): boolean {
    return ['image', 'icon', 'video', 'drawio', 'mermaid', 'formula'].includes(asset.asset_type)
  }

  function formatAssetAspectRatio(asset: AssetResponse): string {
    return asset.approx_aspect_ratio || '-'
  }

  function formatAspectRatioSource(source: string | null | undefined): string {
    if (source === 'auto') return '自动'
    if (source === 'manual') return '人工'
    if (source === 'agent') return '内容助手'
    return '-'
  }

  function formatReferenceName(item: AssetReferenceItem): string {
    if (item.kind === 'component_version') {
      return `${item.name || '组件'} v${item.version_no || '-'}`
    }
    if (item.kind === 'page') {
      const title = item.name || `页面 #${item.id}`
      const projectSuffix = item.project_name ? `（项目：${item.project_name}）` : ''
      const archivedSuffix = item.page_status === 'archived' ? ' [已归档]' : ''
      return `${title}${projectSuffix}${archivedSuffix}`
    }
    if (item.kind === 'project_audio_cue') {
      return `${item.project_name || item.name || `项目 #${item.id}`} · cue: ${item.cue_key || '-'}`
    }
    if (item.kind === 'project_build_extra_asset') {
      return `${item.project_name || item.name || `项目 #${item.id}`}（构建额外资源）`
    }
    if (item.kind === 'active_binding') {
      const ownerKindLabel = item.owner_kind === 'preview_artifact'
        ? '预览快照'
        : item.owner_kind === 'release'
          ? '项目构建'
          : item.owner_kind === 'render_request'
            ? '渲染任务'
            : item.owner_kind || '运行态任务'
      const expiryText = item.expires_at ? ` · 到期 ${formatDateTimeInAppTimezone(item.expires_at)}` : ''
      const ownSuffix = (
        item.owner_kind === 'preview_artifact'
        && item.owner_key
        && item.owner_key === activePreviewArtifactId.value
      )
        ? '（当前弹窗预览）'
        : ''
      return `${ownerKindLabel} ${item.owner_key || `#${item.id}`}${expiryText}${ownSuffix}`
    }
    return item.name || `${item.kind} #${item.id}`
  }

  function canReleaseReferenceBinding(item: AssetReferenceItem): boolean {
    return item.kind === 'active_binding' && item.owner_kind === 'preview_artifact' && Boolean(item.owner_key)
  }

  async function releasePreviewArtifactBinding(item: AssetReferenceItem): Promise<void> {
    if (!canReleaseReferenceBinding(item) || !item.owner_key) return
    const artifactId = item.owner_key
    const confirmed = await createConfirm(
      `确认释放预览快照 ${artifactId} 的资源占用吗？释放后正在查看该快照的预览窗口将失效。`,
      '释放预览占用',
    )
    if (!confirmed) return
    releasingBindingKey.value = artifactId
    try {
      await releasePreviewArtifact(artifactId)
      if (artifactId === activePreviewArtifactId.value) {
        previewPaused.value = true
        activePreviewArtifactId.value = ''
      }
      Message.success('已释放预览快照占用')
      await loadReferences()
    } catch (error) {
      Message.error(getErrorMessage(error, '释放预览占用失败'))
    } finally {
      releasingBindingKey.value = null
    }
  }

  function canOpenReference(item: AssetReferenceItem): boolean {
    if (item.kind === 'component' || item.kind === 'theme' || item.kind === 'font') {
      return true
    }
    if (item.kind === 'component_version') {
      return Boolean(item.component_id)
    }
    if (item.kind === 'page') {
      return item.project_id != null
    }
    if (item.kind === 'project_audio_cue' || item.kind === 'project_build_extra_asset') {
      return Boolean(item.project_id ?? item.id)
    }
    return false
  }

  function goToReference(item: AssetReferenceItem): void {
    if (!canOpenReference(item)) return
    const wid = options.workspaceId.value
    if (item.kind === 'component') {
      void router.push(buildWorkspaceComponentsPath(wid, item.id))
      return
    }
    if (item.kind === 'component_version' && item.component_id) {
      void router.push(buildWorkspaceComponentsPath(wid, item.component_id))
      return
    }
    if (item.kind === 'page' && item.project_id != null) {
      void router.push(buildPageDetailPath(wid, item.project_id, item.id))
      return
    }
    if (item.kind === 'theme' || item.kind === 'font') {
      void router.push(buildWorkspaceThemesPath(wid))
      return
    }
    if (item.kind === 'project_audio_cue' || item.kind === 'project_build_extra_asset') {
      const targetProjectId = item.project_id ?? item.id
      if (targetProjectId) {
        void router.push(buildProjectPagesPath(wid, targetProjectId))
      }
    }
  }

  return {
    detailAsset,
    selectedAsset,
    detailTab,
    contentDraft,
    originalContent,
    referenceSummary,
    referencesLoading,
    referencesLoadError,
    activePreviewArtifactId,
    previewPaused,
    releasingBindingKey,
    saving,
    replacingAsset,
    replaceFileInput,
    editForm,
    editTagsText,
    canSaveContent,
    referenceGroups,
    referenceCountText,
    referenceSummaryText,
    model3dSummary,
    activeReplaceAccept,
    canRecalculateDetailAspectRatio,
    openAssetDetail,
    closeAssetDetail,
    handleDetailDialogVisibleChange,
    handlePreviewArtifactChange,
    resumeDetailPreview,
    loadContent,
    loadReferences,
    saveAssetMetadata,
    saveContent,
    archiveDetailAsset,
    restoreDetailAsset,
    deleteDetailAsset,
    triggerReplace,
    handleReplaceFileChange,
    recalculateDetailAssetAspectRatio,
    syncDetailAssetAfterBackfill,
    closeDetailIfSelected,
    resolveAssetStatusBadgeText,
    canEditAssetAspectRatio,
    formatAssetAspectRatio,
    formatAspectRatioSource,
    formatReferenceName,
    canReleaseReferenceBinding,
    releasePreviewArtifactBinding,
    canOpenReference,
    goToReference,
  }
}

export type AssetDetailController = ReturnType<typeof useAssetDetail>
