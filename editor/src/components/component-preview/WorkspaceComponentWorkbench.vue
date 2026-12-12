<!-- 文件功能：承载工作空间组件右侧工作台，负责预览/编辑/新建状态切换、草稿保存、发布和版本历史。 -->
<template>
  <section class="flex h-full min-h-0 flex-col overflow-hidden bg-surface">
    <div v-if="activeMode === 'empty' || activeMode === 'create'" class="flex h-full items-center justify-center bg-canvas/70 p-6">
      <div class="max-w-sm rounded-xl border border-dashed border-border bg-surface px-7 py-8 text-center">
        <Layers class="mx-auto mb-3 h-10 w-10 text-text-faint" />
        <p class="text-sm font-bold text-text-secondary">{{ activeMode === 'create' ? '正在新增组件草稿' : '请选择组件' }}</p>
        <p class="mt-2 text-xs leading-6 text-text-disabled">
          {{ activeMode === 'create' ? '请在弹窗中完成基础信息、预览配置和源码编辑。' : '点击左侧工作空间组件后会在这里打开预览，也可以新增组件草稿。' }}
        </p>
      </div>
    </div>

    <ComponentPreviewWorkbench
      v-else
      :source="previewSource"
      :refresh-key="previewRefreshKey"
      :title="previewTitle"
      :simplified="simplifiedPreview"
      class="min-h-0 flex-1"
      @preview-refreshed="previewLoading = false"
    >
      <template #title>
        <div class="component-preview-title-inline flex min-w-0 items-center gap-2 overflow-hidden">
          <h3 class="min-w-[6rem] flex-1 truncate text-sm font-bold text-text-strong">{{ previewTitle }}</h3>
          <span v-if="currentComponent?.code" class="component-preview-title-code max-w-[7.5rem] shrink truncate rounded-full bg-surface px-2 py-0.5 text-[10px] font-mono font-bold text-text-muted ring-1 ring-border">
            {{ currentComponent.code }}
          </span>
          <span v-if="currentVersionLabel" class="shrink-0 rounded-full bg-surface-selected px-2 py-0.5 text-[10px] font-black text-accent">
            {{ currentVersionLabel }}
          </span>
        </div>
      </template>

      <template #component-actions="slotProps">
        <UiButton v-if="currentComponent" variant="ghost" size="sm" @click="openVersionHistoryFromPreview(slotProps?.closeFullPreview)">
          <History class="h-3.5 w-3.5" />
          版本
        </UiButton>
        <UiButton
          v-if="currentComponent && !slotProps?.insideFullPreview"
          variant="ghost"
          size="sm"
          :disabled="currentComponent.current_version_no <= 0"
          title="查看引用页面和引用组件"
          @click="openReferenceFromPreview(slotProps?.closeFullPreview)"
        >
          <Link2 class="h-3.5 w-3.5" />
          引用
        </UiButton>
        <UiButton variant="secondary" size="sm" @click="switchToEditModeFromPreview(slotProps?.closeFullPreview)">
          编辑
        </UiButton>
        <UiButton
          v-if="currentComponent"
          variant="primary"
          size="sm"
          :disabled="!canPublish"
          @click="openReleaseFromPreview(slotProps?.closeFullPreview)"
        >
          <Rocket class="h-3.5 w-3.5" />
          发布
        </UiButton>
      </template>
    </ComponentPreviewWorkbench>

    <ComponentPreviewDialog
      :model-value="editorDialogVisible"
      size="workbench"
      close-label="关闭组件编辑"
      @update:model-value="handleEditorDialogVisibleChange"
    >
      <ComponentEditorPane
        :form="draft.form"
        :errors="draft.errors"
        :mode="activeMode === 'create' ? 'create' : 'edit'"
        :saving="saving"
        :preview-loading="previewLoading"
        :can-publish="canPublish"
        :can-view-history="Boolean(currentComponent)"
        class="h-full"
        @update:form="draft.replaceForm"
        @preview-draft="handlePreviewDraft"
        @save-draft="handleSaveDraft"
        @publish="openReleaseDialog"
        @cancel-edit="handleCancelEdit"
        @open-version-history="openVersionHistoryDialog"
        @open-schema-help="showSchemaHelp = true"
      />
    </ComponentPreviewDialog>

    <ComponentVersionHistoryDialog
      :key="currentComponent?.id ?? 'draft'"
      v-model="versionHistoryVisible"
      :loading="versionHistoryLoading"
      :versions="componentVersions"
      :panel="versionHistoryPanel"
      :panel-title="versionHistoryPanelTitle"
      :panel-subtitle="versionHistoryPanelSubtitle"
      :draft-content="draft.form.content"
      :version-content-map="versionContentMap"
      :preview-frame-url="versionPreviewFrameUrl"
      :preview-artifact-id="activeHistoryPreview?.artifact_id ?? ''"
      :preview-missing-asset-names="activeHistoryPreview?.missing_asset_names ?? []"
      :preview-warnings="activeHistoryPreview?.warnings ?? []"
      :previewing-version-no="previewingVersionNo"
      :loading-content-version-no="loadingContentVersionNo"
      :restoring-version-no="restoringVersionNo"
      @preview-version="toggleVersionPreview"
      @retry-preview-version="refreshVersionPreview"
      @diff-version="toggleVersionDiff"
      @restore-version="restoreVersionToDraft"
      @renew-preview="handleVersionPreviewRenew"
    />

    <ComponentReferenceDialog
      v-model="referenceDialogVisible"
      :component="currentComponent"
      :references="componentReferences"
      :loading="referenceLoading"
      :upgrading="referenceUpgrading"
      @refresh="refreshComponentReferences"
      @upgrade="handleUpgradeComponentReferences"
    />

    <ComponentReleaseDialog
      v-model="releaseDialogVisible"
      v-model:release-name="releaseDraftName"
      v-model:change-note="releaseDraftNote"
      :loading="publishing"
      @submit="submitReleaseDialog"
    />

    <UiDialog
      :open="showSchemaHelp"
      title="Preview Schema 配置指南"
      size="standard"
      @update:open="showSchemaHelp = $event"
    >
      <div class="space-y-4 text-sm leading-7 text-text-secondary">
        <p>
          <code class="font-bold text-accent">previewSchema</code>
          用于声明预览时可调的 props、slots、mocks 与 presets，必须是 JSON 对象。
        </p>
        <pre class="overflow-x-auto rounded-xl border border-border bg-canvas p-3 text-xs text-text-emphasis"><code>{
  "props": {
    "title": { "type": "string", "label": "标题", "default": "示例标题" }
  },
  "presets": [
    { "key": "default", "label": "默认", "props": { "title": "示例标题" } }
  ]
}</code></pre>
      </div>
    </UiDialog>
  </section>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRevokedDraft } from '@/composables/useRevokedDraft'
import { History, Layers, Link2, Rocket } from '@lucide/vue'

import {
  getComponentVersionContent,
  getComponentReferences,
  listComponentVersions,
  publishComponent,
  restoreComponentVersionToDraft,
  upgradeComponentReferences,
} from '@/api/catalog'
import { getErrorMessage } from '@/api/http'
import { createComponentVersionPreviewArtifact } from '@/api/preview'
import ComponentEditorPane from '@/components/component-preview/ComponentEditorPane.vue'
import ComponentPreviewDialog from '@/components/component-preview/ComponentPreviewDialog.vue'
import ComponentPreviewWorkbench from '@/components/component-preview/ComponentPreviewWorkbench.vue'
import ComponentReferenceDialog from '@/components/component-preview/ComponentReferenceDialog.vue'
import type { ComponentPreviewWorkbenchSource } from '@/components/component-preview/component-preview-workbench'
import ComponentReleaseDialog from '@/components/component-preview/ComponentReleaseDialog.vue'
import ComponentVersionHistoryDialog from '@/components/component-preview/ComponentVersionHistoryDialog.vue'
import { UiDialog } from '@/components/ui'
import UiButton from '@/components/ui/button/UiButton.vue'
import { useWorkspaceComponentDraft } from '@/composables/useWorkspaceComponentDraft'
import type {
  PreviewArtifactResponse,
  WorkspaceComponentItem,
  WorkspaceComponentReferenceUpgradePayload,
  WorkspaceComponentReferenceUpgradeResponse,
  WorkspaceComponentReferences,
  WorkspaceComponentVersionContent,
  WorkspaceComponentVersionListItem,
} from '@/types/api'
import { createConfirm, Message } from '@/utils/message'

type WorkbenchMode = 'empty' | 'preview' | 'edit' | 'create'
type CloseFullPreviewHandler = (() => void) | undefined

const props = defineProps<{
  workspaceId: number | null
  component: WorkspaceComponentItem | null
  createToken: number
  simplifiedPreview?: boolean
}>()

const emit = defineEmits<{
  'component-saved': [component: WorkspaceComponentItem]
  'component-published': [component: WorkspaceComponentItem]
  'request-list-refresh': []
}>()

const draft = useWorkspaceComponentDraft({ workspaceId: () => props.workspaceId })
useRevokedDraft(() => draft.hasUnsavedSourceChanges.value
  ? { title: draft.form.name || '本地组件', text: JSON.stringify(draft.form, null, 2) } : undefined)
const activeMode = ref<WorkbenchMode>('empty')
const saving = ref(false)
const publishing = ref(false)
const previewLoading = ref(false)
const previewRefreshKey = ref(0)
const editorDialogVisible = ref(false)
const showSchemaHelp = ref(false)
const releaseDialogVisible = ref(false)
const releaseDraftName = ref('')
const releaseDraftNote = ref('')
const versionHistoryVisible = ref(false)
const versionHistoryLoading = ref(false)
const componentVersions = ref<WorkspaceComponentVersionListItem[]>([])
const versionContentMap = ref<Record<number, WorkspaceComponentVersionContent>>({})
const versionPreviewMap = ref<Record<number, PreviewArtifactResponse>>({})
const versionHistoryPanel = ref<{ mode: 'diff' | 'preview'; versionNo: number } | null>(null)
const previewingVersionNo = ref<number | null>(null)
const loadingContentVersionNo = ref<number | null>(null)
const restoringVersionNo = ref<number | null>(null)
const versionPreviewRefreshToken = ref(0)
const referenceDialogVisible = ref(false)
const referenceLoading = ref(false)
const referenceUpgrading = ref(false)
const componentReferences = ref<WorkspaceComponentReferences | null>(null)

const currentComponent = computed(() => draft.currentComponent.value)
const canPublish = computed(() => Boolean(
  currentComponent.value
  && (currentComponent.value.has_unpublished_changes || draft.hasUnsavedSourceChanges.value),
))
const previewTitle = computed(() => currentComponent.value?.name || draft.form.name || '未保存组件草稿')
const currentVersionLabel = computed(() => {
  const component = currentComponent.value
  if (!component || component.current_version_no <= 0) {
    return '未发布'
  }
  return component.has_unpublished_changes
    ? `v${component.current_version_no} + 草稿`
    : `v${component.current_version_no}`
})
const previewSource = computed<ComponentPreviewWorkbenchSource | null>(() => {
  if (activeMode.value === 'empty') {
    return null
  }
  return {
    kind: 'workspace-draft',
    workspaceId: props.workspaceId,
    componentId: currentComponent.value?.id ?? null,
    componentName: draft.form.name || currentComponent.value?.name || '未保存组件草稿',
    content: draft.form.content,
    previewSchema: draft.form.preview_schema,
    isDraftPreview: !currentComponent.value || currentComponent.value.has_unpublished_changes || draft.hasUnsavedSourceChanges.value,
    componentType: draft.form.component_type,
  }
})
const activeHistoryVersion = computed(() => {
  const versionNo = versionHistoryPanel.value?.versionNo
  if (!versionNo) return null
  return componentVersions.value.find(item => item.version_no === versionNo) ?? null
})
const activeHistoryPreview = computed(() => {
  const versionNo = versionHistoryPanel.value?.versionNo
  if (!versionNo) return null
  return versionPreviewMap.value[versionNo] ?? null
})
const versionPreviewFrameUrl = computed(() => {
  const previewUrl = activeHistoryPreview.value?.preview_url
  if (!previewUrl) return ''
  try {
    const nextUrl = new URL(previewUrl)
    nextUrl.searchParams.set('t', String(versionPreviewRefreshToken.value))
    return nextUrl.toString()
  } catch {
    return previewUrl
  }
})
const versionHistoryPanelTitle = computed(() => {
  if (!versionHistoryPanel.value || !activeHistoryVersion.value) return '发布版本详情'
  return versionHistoryPanel.value.mode === 'diff'
    ? `版本差异 · v${activeHistoryVersion.value.version_no}`
    : `版本预览 · v${activeHistoryVersion.value.version_no}`
})
const versionHistoryPanelSubtitle = computed(() => {
  if (!versionHistoryPanel.value || !activeHistoryVersion.value) {
    return '在左侧选择一个发布版本查看差异或预览。'
  }
  if (versionHistoryPanel.value.mode === 'diff') {
    return '展示所选发布版本与当前草稿之间的源码差异。'
  }
  return activeHistoryVersion.value.release_name || activeHistoryVersion.value.version_label
})

watch(
  () => [
    props.component?.id ?? '',
    props.component?.updated_at ?? '',
    props.component?.current_version_no ?? '',
    props.component?.has_unpublished_changes ? 'dirty' : 'clean',
  ].join(':'),
  () => {
    if (!props.component) {
      if (activeMode.value !== 'create') {
        activeMode.value = 'empty'
      }
      resetReferenceState()
      return
    }
    draft.loadFromComponent(props.component)
    resetVersionHistoryState()
    resetReferenceState()
    activeMode.value = 'preview'
    editorDialogVisible.value = false
    previewRefreshKey.value += 1
  },
  { immediate: true },
)

watch(
  () => props.createToken,
  (createToken) => {
    if (createToken <= 0) {
      return
    }
    draft.resetForCreate()
    resetVersionHistoryState()
    resetReferenceState()
    activeMode.value = 'create'
    editorDialogVisible.value = true
  },
  { immediate: true },
)

/**
 * 打开组件编辑弹窗，复用当前草稿表单。
 */
function switchToEditMode(): void {
  activeMode.value = currentComponent.value ? 'preview' : 'create'
  editorDialogVisible.value = true
}

/**
 * 从完整预览弹窗进入编辑时，先关闭完整预览，避免弹窗叠加。
 * @param closeFullPreview 预览工作台传入的完整预览关闭函数
 */
function switchToEditModeFromPreview(closeFullPreview?: CloseFullPreviewHandler): void {
  closeFullPreview?.()
  switchToEditMode()
}

/**
 * 关闭编辑弹窗。已有组件回到预览，新建草稿回到空态。
 */
function handleCancelEdit(): void {
  editorDialogVisible.value = false
  if (currentComponent.value) {
    draft.loadFromComponent(currentComponent.value)
    activeMode.value = 'preview'
    return
  }
  draft.resetForCreate()
  activeMode.value = 'empty'
}

/**
 * 处理编辑弹窗外壳关闭事件，关闭时走统一取消逻辑。
 * @param visible 弹窗是否可见
 */
function handleEditorDialogVisibleChange(visible: boolean): void {
  if (visible) {
    editorDialogVisible.value = true
    return
  }
  handleCancelEdit()
}

/**
 * 保存当前组件草稿后切回右侧预览，确保刷新或切换组件不会丢失刚预览的内容。
 */
async function handlePreviewDraft(): Promise<void> {
  previewLoading.value = true
  const savedComponent = await handleSaveDraft({ previewAfterSave: true })
  if (!savedComponent) {
    previewLoading.value = false
  }
}

/**
 * 保存当前草稿，并同步最新组件给父层和左侧列表。
 * @param options 保存后的界面行为
 */
async function handleSaveDraft(options: { previewAfterSave?: boolean } = {}): Promise<WorkspaceComponentItem | null> {
  saving.value = true
  const wasEditMode = Boolean(currentComponent.value)
  try {
    const savedComponent = await draft.saveDraft()
    if (!savedComponent) {
      return null
    }
    Message.success(wasEditMode ? '组件草稿已保存。' : '组件草稿已创建。发布后才能被页面或其他组件引用。')
    emit('component-saved', savedComponent)
    emit('request-list-refresh')
    activeMode.value = 'preview'
    if (options.previewAfterSave) {
      editorDialogVisible.value = false
    }
    previewRefreshKey.value += 1
    return savedComponent
  } catch (error) {
    Message.error(getErrorMessage(error, '保存失败'))
    return null
  } finally {
    saving.value = false
  }
}

/**
 * 打开发布确认弹窗，默认发布名指向下一版本。
 */
function openReleaseDialog(): void {
  const component = currentComponent.value
  if (!component) return
  releaseDraftName.value = component.current_version_no > 0
    ? `v${component.current_version_no + 1}`
    : 'v1'
  releaseDraftNote.value = ''
  releaseDialogVisible.value = true
}

/**
 * 提交组件发布；如果存在未保存源码，先保存草稿再发布。
 */
async function submitReleaseDialog(): Promise<void> {
  const component = currentComponent.value
  if (!component || publishing.value) return

  publishing.value = true
  try {
    if (draft.hasUnsavedSourceChanges.value) {
      publishing.value = false
      const savedComponent = await handleSaveDraft()
      publishing.value = true
      if (!savedComponent || draft.hasUnsavedSourceChanges.value) {
        Message.error('草稿保存未完成，暂不能发布。')
        return
      }
    }

    const latestComponent = currentComponent.value
    if (!latestComponent) return
    const published = await publishComponent(latestComponent.id, {
      draft_revision: latestComponent.draft_revision,
      release_name: releaseDraftName.value.trim() || null,
      change_note: releaseDraftNote.value.trim() || null,
    })
    draft.loadFromComponent(published)
    releaseDialogVisible.value = false
    releaseDraftName.value = ''
    releaseDraftNote.value = ''
    Message.success(`组件已发布为 v${published.current_version_no}。`)
    emit('component-published', published)
    emit('request-list-refresh')
    activeMode.value = 'preview'
    editorDialogVisible.value = false
    previewRefreshKey.value += 1
    await refreshVersionHistory()
  } catch (error) {
    Message.error(getErrorMessage(error, '发布组件版本失败'))
  } finally {
    publishing.value = false
  }
}

/**
 * 打开发布历史弹窗并加载版本列表。
 */
async function openVersionHistoryDialog(): Promise<void> {
  if (!currentComponent.value) return
  versionHistoryVisible.value = true
  await refreshVersionHistory()
}

/**
 * 从预览操作区打开发布历史；完整预览中触发时先关闭完整预览弹窗。
 * @param closeFullPreview 预览工作台传入的完整预览关闭函数
 */
async function openVersionHistoryFromPreview(closeFullPreview?: CloseFullPreviewHandler): Promise<void> {
  closeFullPreview?.()
  await openVersionHistoryDialog()
}

/**
 * 打开引用关系弹窗，并立即读取最新直接引用索引。
 */
async function openReferenceDialog(): Promise<void> {
  if (!currentComponent.value || currentComponent.value.current_version_no <= 0) return
  referenceDialogVisible.value = true
  await refreshComponentReferences()
}

/**
 * 从预览操作区打开引用关系；完整预览中触发时先关闭完整预览弹窗。
 * @param closeFullPreview 预览工作台传入的完整预览关闭函数
 */
async function openReferenceFromPreview(closeFullPreview?: CloseFullPreviewHandler): Promise<void> {
  closeFullPreview?.()
  await openReferenceDialog()
}

/**
 * 从预览操作区打开发布弹窗；完整预览中触发时先关闭完整预览弹窗。
 * @param closeFullPreview 预览工作台传入的完整预览关闭函数
 */
function openReleaseFromPreview(closeFullPreview?: CloseFullPreviewHandler): void {
  closeFullPreview?.()
  openReleaseDialog()
}

/**
 * 重新读取当前组件被页面和其他组件直接引用的情况。
 */
async function refreshComponentReferences(): Promise<void> {
  if (!currentComponent.value) return
  referenceLoading.value = true
  try {
    componentReferences.value = await getComponentReferences(currentComponent.value.id)
  } catch (error) {
    Message.error(getErrorMessage(error, '加载组件引用关系失败'))
  } finally {
    referenceLoading.value = false
  }
}

/**
 * 批量升级弹窗中勾选的页面与组件草稿引用。
 * @param payload 勾选的页面 ID 和组件 ID
 */
async function handleUpgradeComponentReferences(payload: WorkspaceComponentReferenceUpgradePayload): Promise<void> {
  if (!currentComponent.value || referenceUpgrading.value) return
  referenceUpgrading.value = true
  try {
    const refs = componentReferences.value
    if (!refs) return
    const result = await upgradeComponentReferences(currentComponent.value.id, {
      ...payload, target_version: refs.current_version_no,
      page_versions: Object.fromEntries(refs.page_references.map(item => [item.page_id, item.current_version_no])),
      draft_revisions: Object.fromEntries(refs.component_references.filter(item => item.draft_revision != null)
        .map(item => [item.component_id, item.draft_revision!])),
    })
    showReferenceUpgradeResult(result)
    emit('request-list-refresh')
    await refreshComponentReferences()
  } catch (error) {
    Message.error(getErrorMessage(error, '更新引用失败'))
  } finally {
    referenceUpgrading.value = false
  }
}

/**
 * 展示引用批量升级结果，区分成功、跳过和失败。
 */
function showReferenceUpgradeResult(result: WorkspaceComponentReferenceUpgradeResponse): void {
  const updatedCount = result.updated_pages.length + result.updated_components.length
  if (result.failures.length > 0) {
    Message.error(`已更新 ${updatedCount} 项，${result.failures.length} 项失败。`)
    return
  }
  if (updatedCount > 0) {
    const skippedText = result.skipped.length ? `，跳过 ${result.skipped.length} 项` : ''
    Message.success(`已更新 ${result.updated_pages.length} 个页面、${result.updated_components.length} 个组件草稿${skippedText}。`)
    return
  }
  Message.warning(result.skipped.length ? `没有可更新引用，已跳过 ${result.skipped.length} 项。` : '没有可更新引用。')
}

async function refreshVersionHistory(): Promise<void> {
  if (!currentComponent.value) return
  versionHistoryLoading.value = true
  try {
    componentVersions.value = await listComponentVersions(currentComponent.value.id)
  } catch (error) {
    Message.error(getErrorMessage(error, '加载组件发布历史失败'))
  } finally {
    versionHistoryLoading.value = false
  }
}

async function ensureVersionContent(versionNo: number): Promise<WorkspaceComponentVersionContent> {
  if (!currentComponent.value) {
    throw new Error('缺少当前组件')
  }
  const cached = versionContentMap.value[versionNo]
  if (cached) {
    return cached
  }
  const content = await getComponentVersionContent(currentComponent.value.id, versionNo)
  versionContentMap.value = {
    ...versionContentMap.value,
    [versionNo]: content,
  }
  return content
}

async function ensureVersionPreview(versionNo: number): Promise<PreviewArtifactResponse> {
  if (!currentComponent.value) {
    throw new Error('缺少当前组件')
  }
  const cached = versionPreviewMap.value[versionNo]
  if (cached) {
    return cached
  }
  const preview = await createComponentVersionPreviewArtifact(currentComponent.value.id, versionNo)
  versionPreviewMap.value = {
    ...versionPreviewMap.value,
    [versionNo]: preview,
  }
  if (preview.missing_asset_names?.length) {
    Message.warning(preview.warnings?.[0] || `该历史版本缺失资源（${preview.missing_asset_names.join('、')}），已自动降级预览。`)
  }
  return preview
}

/** 基于原发布版本重新创建 artifact，并丢弃切换组件后的迟到结果。 */
async function refreshVersionPreview(versionNo: number): Promise<void> {
  const componentId = currentComponent.value?.id
  if (!componentId || previewingVersionNo.value !== null) return
  previewingVersionNo.value = versionNo
  try {
    const preview = await createComponentVersionPreviewArtifact(componentId, versionNo)
    if (componentId !== currentComponent.value?.id) return
    versionPreviewMap.value = { ...versionPreviewMap.value, [versionNo]: preview }
    versionPreviewRefreshToken.value = Date.now()
    if (preview.missing_asset_names?.length) {
      Message.warning(preview.warnings?.[0] || `该历史版本缺失资源（${preview.missing_asset_names.join('、')}），已自动降级预览。`)
    }
  } catch (error) {
    if (componentId === currentComponent.value?.id) Message.error(getErrorMessage(error, '重新生成组件发布版本预览失败。'))
  } finally {
    if (componentId === currentComponent.value?.id) previewingVersionNo.value = null
  }
}

/** 组件历史版本预览续签成功后写回本地映射，避免重新计算或切换选项卡时丢失新票据。 */
function handleVersionPreviewRenew(versionNo: number, newUrl: string): void {
  const existing = versionPreviewMap.value[versionNo]
  if (existing) {
    versionPreviewMap.value = {
      ...versionPreviewMap.value,
      [versionNo]: {
        ...existing,
        preview_url: newUrl,
      },
    }
  }
}

async function toggleVersionDiff(versionNo: number): Promise<void> {
  if (versionHistoryPanel.value?.mode === 'diff' && versionHistoryPanel.value.versionNo === versionNo) {
    versionHistoryPanel.value = null
    return
  }

  loadingContentVersionNo.value = versionNo
  try {
    await ensureVersionContent(versionNo)
    versionHistoryPanel.value = { mode: 'diff', versionNo }
  } catch (error) {
    Message.error(getErrorMessage(error, '读取组件发布版本源码失败'))
  } finally {
    loadingContentVersionNo.value = null
  }
}

async function toggleVersionPreview(versionNo: number): Promise<void> {
  if (versionHistoryPanel.value?.mode === 'preview' && versionHistoryPanel.value.versionNo === versionNo) {
    versionHistoryPanel.value = null
    return
  }

  previewingVersionNo.value = versionNo
  try {
    await ensureVersionPreview(versionNo)
    versionPreviewRefreshToken.value = Date.now()
    versionHistoryPanel.value = { mode: 'preview', versionNo }
  } catch (error) {
    Message.error(getErrorMessage(error, '生成组件发布版本预览失败'))
  } finally {
    previewingVersionNo.value = null
  }
}

async function restoreVersionToDraft(versionNo: number): Promise<void> {
  if (!currentComponent.value) return
  const version = componentVersions.value.find(item => item.version_no === versionNo)
  const displayName = version?.release_name || `v${versionNo}`
  const confirmed = await createConfirm(
    `确认将 ${displayName} 恢复到当前草稿吗？外部引用不会变化，直到你再次发布。`,
    '恢复发布版本到草稿',
  )
  if (!confirmed) return

  restoringVersionNo.value = versionNo
  try {
    const restored = await restoreComponentVersionToDraft(currentComponent.value.id, versionNo, {
      draft_revision: currentComponent.value.draft_revision,
      change_note: `恢复 ${displayName} 到草稿`,
    })
    applyRestoredDraft(restored, '已恢复到草稿，请确认后再发布新版本。', false)
    await refreshVersionHistory()
  } catch (error) {
    const responseData = (error as {
      response?: {
        data?: {
          code?: string
          data?: { missing_asset_names?: string[] }
          missing_asset_names?: string[]
        }
      }
    } | null)?.response?.data
    if (responseData?.code === 'COMPONENT_VERSION_MISSING_ASSETS') {
      const missingNames = responseData.data?.missing_asset_names ?? responseData.missing_asset_names ?? []
      const forceConfirmed = await createConfirm(
        `${displayName} 引用的以下资源已从工作空间删除：${missingNames.join('、') || '未知资源'}。确认继续恢复到草稿吗？恢复后请替换或补齐缺失资源后再发布。`,
        '历史版本存在缺失资源',
      )
      if (!forceConfirmed) return
      try {
        const restored = await restoreComponentVersionToDraft(currentComponent.value.id, versionNo, {
      draft_revision: currentComponent.value.draft_revision,
          change_note: `恢复 ${displayName} 到草稿`,
          allow_missing_assets: true,
        })
        applyRestoredDraft(restored, '已恢复到草稿，请替换或补齐缺失资源后再发布。', true)
        await refreshVersionHistory()
      } catch (retryError) {
        Message.error(getErrorMessage(retryError, '恢复组件发布版本失败'))
      }
      return
    }
    Message.error(getErrorMessage(error, '恢复组件发布版本失败'))
  } finally {
    restoringVersionNo.value = null
  }
}

/** 将恢复接口返回的最新草稿写入工作台并切换至草稿预览。 */
function applyRestoredDraft(
  restored: WorkspaceComponentItem,
  messageText: string,
  warnMissingAssets: boolean,
): void {
  draft.loadFromComponent(restored)
  versionContentMap.value = {}
  versionPreviewMap.value = {}
  versionHistoryPanel.value = null
  if (warnMissingAssets) {
    Message.warning(messageText)
  } else {
    Message.success(messageText)
  }
  emit('component-saved', restored)
  emit('request-list-refresh')
  activeMode.value = 'preview'
  previewRefreshKey.value += 1
}

/**
 * 清空发布历史临时状态。
 */
function resetVersionHistoryState(): void {
  releaseDialogVisible.value = false
  releaseDraftName.value = ''
  releaseDraftNote.value = ''
  versionHistoryVisible.value = false
  versionHistoryLoading.value = false
  componentVersions.value = []
  versionContentMap.value = {}
  versionPreviewMap.value = {}
  versionHistoryPanel.value = null
  previewingVersionNo.value = null
  loadingContentVersionNo.value = null
  restoringVersionNo.value = null
}

/**
 * 清空引用关系弹窗临时状态。
 */
function resetReferenceState(): void {
  referenceDialogVisible.value = false
  referenceLoading.value = false
  referenceUpgrading.value = false
  componentReferences.value = null
}
</script>

