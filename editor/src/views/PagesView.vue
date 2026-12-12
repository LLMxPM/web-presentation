<!-- 文件功能：展示指定项目内的页面资源列表，并集中承载页面编辑、归档、路由分组与项目级配置入口。 -->
<template>
  <div data-testid="project-pages-view" class="pages-view flex h-full min-h-0 flex-col">
    <header class="mb-4 shrink-0 animate-in fade-in slide-in-from-top-4 duration-700">
      <PageTitleBar
        v-if="projectDetails"
        :title="projectDetails.name"
        :code="projectTitleCode"
        :description="projectDetails.description"
      >
        <template #title-leading>
          <UiIconButton 
            label="返回空间首页" 
            variant="ghost"
            size="xs" 
            :disabled="!workspaceId" 
            @click="goToWorkspaceHome"
          >
            <ArrowLeft class="h-4 w-4" />
          </UiIconButton>
        </template>
        <template #title-actions>
          <UiIconButton 
            label="修改项目基础信息" 
            variant="ghost"
            size="xs" 
            :disabled="!projectDetails" 
            @click="openProjectIdentityDialog"
          >
            <SquarePen class="h-4 w-4" />
          </UiIconButton>
        </template>
        <template #actions>
          <CommandBar class="pages-command-bar w-full" label="项目页面操作">
            <template #actions>
              <div class="flex items-center gap-1">
                <UiIconSegmented
                  :model-value="pageCardSize"
                  :options="pageCardSizeOptions"
                  size="xs"
                  aria-label="预览卡片大小"
                  @update:model-value="setPageCardSize"
                />
                <div class="mx-0.5 h-5 w-px bg-border"></div>
                <UiButton
                  variant="primary"
                  size="sm"
                  :loading="previewLoading"
                  :disabled="!projectDetails"
                  title="打开 Runtime 预览；在 Runtime 窗口点击“进入放映”后全屏播放，每次生成新的只读快照"
                  @click="handlePreviewProject"
                >
                  <template #icon>
                    <Play class="h-4 w-4" />
                  </template>
                  放映
                </UiButton>
                <UiButton
                  variant="secondary"
                  size="sm"
                  :loading="exportValidationProjectId === projectId"
                  :disabled="!projectDetails || exportPackagePending"
                  @click="exportTemplateDialogVisible = true"
                >
                  <template #icon>
                    <Download class="h-4 w-4" />
                  </template>
                  导出
                </UiButton>
                <UiButton variant="ghost" size="sm" :disabled="!projectDetails" @click="openPresentationConfigDialog">
                  <template #icon>
                    <SlidersHorizontal class="h-4 w-4" />
                  </template>
                  项目设置
                </UiButton>
                <UiButton variant="ghost" size="sm" :disabled="!projectDetails" @click="openSuggestedReferenceAssetsDialog">
                  <template #icon>
                    <Image class="h-4 w-4" />
                  </template>
                  资源
                </UiButton>
                <UiButton variant="ghost" size="sm" :disabled="!projectDetails" @click="openSuggestedComponentsDialog">
                  <template #icon>
                    <Layers class="h-4 w-4" />
                  </template>
                  组件
                </UiButton>
                <UiIconButton
                  label="刷新页面列表"
                  size="sm"
                  :disabled="!projectDetails"
                  @click="handleRefreshPages"
                >
                  <RefreshCw class="h-4 w-4" />
                </UiIconButton>
              </div>
            </template>
          </CommandBar>
        </template>
      </PageTitleBar>
    </header>

    <DataState
      :state="pageDataState"
      title="页面列表暂不可用"
      :description="query.isError.value ? '无法读取当前项目的页面，请重试。' : undefined"
      @retry="query.refetch()"
    >
    <div class="min-h-0 h-full space-y-5 overflow-y-auto pb-8 pr-1">
      <RoutedPageSection
        :entries="routedPageEntries"
        :project-ready="!!projectDetails"
        :refreshable-screenshot-count="routedRefreshableScreenshotCount"
        :batch-screenshot-refresh-scope="batchScreenshotRefreshScope"
        :batch-screenshot-refreshing="batchScreenshotRefreshing"
        :screenshot-pending-page-id="screenshotPendingPageId"
        :archiving-page-id="archivingPageId"
        :batchable-count="routedPagesForBatch.length"
        :is-all-selected="isAllRoutedSelected"
        :selected-count="selectedRoutedPages.length"
        :selected-page-ids="selectedRoutedPageIds"
        :batch-action-pending="batchActionPending"
        :batch-progress-text="routedBatchScreenshotDownloadProgressText"
        :page-card-grid-style="pageCardGridStyle"
        :screenshot-aspect-ratio="projectScreenshotAspectRatio"
        @refresh-screenshots="handleRefreshSectionPageScreenshots('routed')"
        @open-route-config="openRouteConfigDialog"
        @open-build="openBuildDialog"
        @select-all-change="handleRoutedSelectAllChange"
        @batch-remove-route="handleBatchRemoveFromRoute"
        @batch-download-screenshots="handleBatchDownloadScreenshots('routed')"
        @open-batch-copy="openBatchCopyDialog('routed')"
        @batch-archive-pages="handleBatchArchivePages('routed')"
        @clear-selection="clearRoutedSelection"
        @open-page="goToPage"
        @page-select-change="handleRoutedPageSelectionChange"
        @copy-page="openPageCopyDialog"
        @save-page-screenshot="handleSavePageScreenshot"
        @archive-page="handleArchivePage"
      />

      <UnroutedPageSection
        :pages="unroutedPages"
        :project-ready="!!projectDetails"
        :refreshable-screenshot-count="unroutedRefreshableScreenshotCount"
        :batch-screenshot-refresh-scope="batchScreenshotRefreshScope"
        :batch-screenshot-refreshing="batchScreenshotRefreshing"
        :screenshot-pending-page-id="screenshotPendingPageId"
        :archiving-page-id="archivingPageId"
        :page-route-pending-id="pageRoutePendingId"
        :is-all-selected="isAllUnroutedSelected"
        :selected-count="selectedUnroutedPages.length"
        :selected-page-ids="selectedUnroutedPageIds"
        :batch-action-pending="batchActionPending"
        :batch-progress-text="unroutedBatchScreenshotDownloadProgressText"
        :page-card-grid-style="pageCardGridStyle"
        :screenshot-aspect-ratio="projectScreenshotAspectRatio"
        @refresh-screenshots="handleRefreshSectionPageScreenshots('unrouted')"
        @open-archived-pages="archivedPagesDialogVisible = true"
        @select-all-change="handleUnroutedSelectAllChange"
        @batch-add-route="handleBatchAddToRoute"
        @batch-download-screenshots="handleBatchDownloadScreenshots('unrouted')"
        @open-batch-copy="openBatchCopyDialog('unrouted')"
        @batch-archive-pages="handleBatchArchivePages('unrouted')"
        @clear-selection="clearUnroutedSelection"
        @open-page="goToPage"
        @page-select-change="handleUnroutedPageSelectionChange"
        @add-page-route="handleAddPageToRoute"
        @copy-page="openPageCopyDialog"
        @save-page-screenshot="handleSavePageScreenshot"
        @archive-page="handleArchivePage"
        @open-create="openCreateDialog"
      />
    </div>
    </DataState>

    <UiDialog :open="dialogVisible" title="新增页面" size="wide" @update:open="dialogVisible = $event">
      <div class="space-y-6">
        <UiFormField label="标题" required :error="errors.title" v-slot="field">
          <UiInput
            v-model="form.title"
            :input-id="field.inputId"
            :described-by="field.describedBy"
            :invalid="field.invalid"
            placeholder="请输入页面标题"
            required
          />
        </UiFormField>

        <UiFormField label="摘要说明" v-slot="field">
          <UiInput
            v-model="form.summary"
            type="textarea"
            :input-id="field.inputId"
            :described-by="field.describedBy"
            :invalid="field.invalid"
            placeholder="简要概括此页面的核心职责"
            :rows="2"
          />
        </UiFormField>

        <div class="space-y-1.5 border-t border-border-muted pt-2">
          <div class="flex flex-wrap items-center justify-between gap-3">
            <label class="ml-1 text-sm font-semibold text-text-emphasis">
              页面代码
              <span class="text-danger">*</span>
            </label>
          </div>
          <MonacoCodeEditor v-model="form.page_content" language="vue" :auto-save-delay="0"
            height="320px" :completion-config="{ includeDefault: true }" />
          <p v-if="errors.page_content" class="ml-1 mt-0.5 text-xs text-danger">{{ errors.page_content }}</p>
        </div>
      </div>
      <template #footer>
        <UiButton variant="ghost" @click="dialogVisible = false">取消</UiButton>
        <UiButton variant="primary" :loading="saving" @click="handleCreate">确 认 注入</UiButton>
      </template>
    </UiDialog>

    <PageCopyToProjectDialog
      v-model="pageCopyDialogVisible"
      :page="copyingPage"
      :workspace-id="workspaceId"
      :current-project-id="projectId"
      :loading="pageCopySaving"
      @submit="handlePageCopySubmit"
    />

    <PageBatchCopyToProjectDialog
      v-model="batchCopyDialogVisible"
      :pages="batchCopyPages"
      :workspace-id="workspaceId"
      :current-project-id="projectId"
      :loading="batchActionPending === 'copy'"
      @submit="handleBatchCopySubmit"
    />

    <ArchivedPagesDialog v-model="archivedPagesDialogVisible" :project-id="projectId"
      :screenshot-aspect-ratio="projectScreenshotAspectRatio" />

    <ProjectIdentityDialog v-model="projectIdentityDialogVisible" :project="projectDetails"
      :loading="projectIdentitySaving" @submit="handleProjectIdentityUpdate" />

    <ProjectPresentationConfigDialog v-model="presentationConfigDialogVisible" :project="projectDetails"
      :workspace-id="workspaceId" :default-theme-key="workspaceQuery.data.value?.default_theme_key ?? null"
      :initial-tab="presentationConfigInitialTab"
      :loading="presentationConfigSaving" @save="handlePresentationConfigSave"
      @open-route-config="handlePresentationOpenRouteConfig" />

    <ProjectSuggestedReferenceAssetsDialog
      v-model="suggestedReferenceAssetsDialogVisible"
      :project-id="projectDetails?.id ?? null"
      :workspace-id="workspaceId"
      @saved="handleProjectSuggestedReferenceAssetsSaved"
    />

    <ProjectSuggestedComponentsDialog
      v-model="suggestedComponentsDialogVisible"
      :project-id="projectDetails?.id ?? null"
      :workspace-id="workspaceId"
      :project-name="projectDetails?.name ?? null"
      @saved="handleProjectSuggestedComponentsSaved"
    />

    <ProjectRouteConfigDialog v-model="routeConfigDialogVisible" :project="projectDetails" :loading="routeSaving"
      @save="handleRouteSave" @open-project-settings="handleRouteOpenProjectSettings" />

    <ProjectBuildDialog v-model="projectBuildDialogVisible" :history="buildHistory"
      :history-loading="buildHistoryQuery.isFetching.value" :latest-job="latestBuildJob"
      :latest-job-id="latestBuildJob?.id ?? null" :default-base-url="latestBuildJob?.base_url ?? './'"
      :workspace-id="workspaceId" :build-extra-assets-json="projectDetails?.build_extra_assets_json ?? null"
      :automatic-asset-names="projectBuildAutomaticAssetNames"
      :resource-issue-code="projectBuildResourceIssueCode" :resource-issue="projectBuildResourceIssue"
      :extra-assets-saving="projectBuildExtraAssetsSaving" :loading="projectBuildSubmitting"
      :deleting-job-id="deletingBuildArtifactJobId"
      :downloading-job-id="downloadingBuildArtifactJobId"
      @refresh="handleBuildHistoryRefresh" @download="handleBuildArtifactDownload"
      @open="handleBuildArtifactOpen" @delete="handleBuildArtifactDelete"
      @save-extra-assets="handleProjectBuildExtraAssetsSave"
      @submit="handleProjectBuildSubmit" />

    <ProjectTemplateExportDialog
      v-model:open="exportTemplateDialogVisible"
      :project="projectDetails"
      @validation-change="exportValidationProjectId = $event"
      @package-change="exportPackagePending = $event"
    />
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, onUnmounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useMutation, useQuery, useQueryClient } from '@tanstack/vue-query'
import {
  ArrowLeft,
  Download,
  Image,
  Layers,
  Play,
  RefreshCw,
  SlidersHorizontal,
  SquarePen,
} from '@lucide/vue'

import {
  createProjectBuildJob,
  deleteProjectBuildArtifact,
  downloadProjectBuildArtifact,
  getProjectBuildAssetSummary,
  getLatestProjectBuildJob,
  getProjectBuildJob,
  getProjectBuildJobAccess,
  listProjectBuildJobs,
} from '@/api/builds'
import {
  copyPageToProject,
  createPage,
  getProject,
  getProjectRoutes,
  getWorkspace,
  batchRefreshPageScreenshotJobs,
  listPages,
  replaceProjectRoutes,
  savePageScreenshot,
  downloadPageScreenshotsArchive,
  updatePage,
  updateProject,
  waitForPageScreenshotJobGroup,
} from '@/api/catalog'
import { openProjectPresentation, preopenProjectPresentationWindow } from '@/utils/project-presentation'
import { getErrorCode, getErrorData, getErrorMessage } from '@/api/http'
import MonacoCodeEditor from '@/components/editor/MonacoCodeEditor.vue'
import CommandBar from '@/components/patterns/CommandBar.vue'
import DataState from '@/components/patterns/DataState.vue'
import PageTitleBar from '@/components/layout/PageTitleBar.vue'
import ArchivedPagesDialog from '@/components/page/ArchivedPagesDialog.vue'
import PageBatchCopyToProjectDialog from '@/components/page/PageBatchCopyToProjectDialog.vue'
import PageCopyToProjectDialog from '@/components/page/PageCopyToProjectDialog.vue'
import RoutedPageSection from '@/components/page/RoutedPageSection.vue'
import UnroutedPageSection from '@/components/page/UnroutedPageSection.vue'
import type {
  PageBatchAction,
  PageBatchScope,
  PageCardSize,
  RoutedPageEntry,
} from '@/components/page/page-list-types'
import ProjectBuildDialog from '@/components/project/ProjectBuildDialog.vue'
import ProjectIdentityDialog from '@/components/project/ProjectIdentityDialog.vue'
import ProjectPresentationConfigDialog from '@/components/project/ProjectPresentationConfigDialog.vue'
import ProjectRouteConfigDialog from '@/components/project/ProjectRouteConfigDialog.vue'
import ProjectSuggestedComponentsDialog from '@/components/project/ProjectSuggestedComponentsDialog.vue'
import ProjectSuggestedReferenceAssetsDialog from '@/components/project/ProjectSuggestedReferenceAssetsDialog.vue'
import ProjectTemplateExportDialog from '@/components/project/ProjectTemplateExportDialog.vue'
import { UiButton, UiDialog, UiFormField, UiIconButton, UiIconSegmented, UiInput } from '@/components/ui'
import { useAgentSidebarExpanded } from '@/composables/agent-sidebar-state'
import type {
  PageCopyToProjectPayload,
  PageFileType,
  PageItem,
  ProjectAudioSettings,
  ProjectBuildJob,
  ProjectBuildResourceIssueData,
  ProjectMenuMode,
  ProjectRouteItemWrite,
  SlideshowSettings,
  SuggestedComponentItem,
  ProjectSuggestedReferenceAssetItem,
} from '@/types/api'
import { Message, createConfirm } from '@/utils/message'
import { canDownloadProjectBuildArtifact, canOpenProjectBuildArtifact } from '@/utils/project-build'
import { appendRootPageRoute, mapRouteTreeToWriteItems } from '@/utils/project-route'
import { buildPageDetailPath, buildWorkspaceHomePath } from '@/utils/workspace-routes'
import {
  type AgentProjectPagesMutationDetail,
  type BatchScreenshotDownloadProgress,
  buildScreenshotNotReadyMessage,
  compareNumberTuple,
  getSavedProjectBuildExtraAssetNames,
  getRouteBindingOrderKey,
  getSortedRouteBindings,
  isDownloadableLatestScreenshotPage,
  isRefreshableScreenshotPage,
  isSameStringArray,
  normalizeProjectBuildExtraAssetNames,
  normalizeRoutePath,
  pageCardSizeOptions,
  persistPageCardSize,
  type ProjectBuildSubmitPayload,
  readStoredPageCardSize,
  removePagesFromProjectRoutes,
  showBatchResultMessage,
} from '@/views/pages-view-helpers'

const route = useRoute()
const router = useRouter()
const queryClient = useQueryClient()
const agentSidebarExpanded = useAgentSidebarExpanded()

const workspaceId = computed(() => parseInt(route.params.workspaceId as string, 10))
const projectId = computed(() => parseInt(route.params.projectId as string, 10))

const query = useQuery(
  computed(() => ({
    queryKey: ['pages-by-project', projectId.value, 'active'],
    queryFn: () => listPages({ page: 1, page_size: 100, project_id: projectId.value, status: 'active' }),
    enabled: !!projectId.value,
  })),
)

const projectQuery = useQuery(
  computed(() => ({
    queryKey: ['project', projectId.value],
    queryFn: () => getProject(projectId.value),
    enabled: !!projectId.value,
  })),
)

const workspaceQuery = useQuery(
  computed(() => ({
    queryKey: ['workspace', workspaceId.value],
    queryFn: () => getWorkspace(workspaceId.value),
    enabled: !!workspaceId.value,
  })),
)

const projectDetails = computed(() => projectQuery.data.value ?? null)
const projectTitleCode = computed(() => (agentSidebarExpanded.value ? null : projectDetails.value?.code ?? null))
const projectScreenshotAspectRatio = computed(() => {
  const width = Number(projectDetails.value?.page_width ?? 0)
  const height = Number(projectDetails.value?.page_height ?? 0)
  return width > 0 && height > 0 ? `${width} / ${height}` : '16 / 9'
})
const pageCardSize = ref<PageCardSize>(readStoredPageCardSize())
const currentPageCardSizeOption = computed(() => {
  return pageCardSizeOptions.find(option => option.value === pageCardSize.value) ?? pageCardSizeOptions[1]
})
const pageCardGridStyle = computed(() => ({
  // 保留空轨道，使两个分区始终按同一列宽排版；现有卡片仍均分整行可用空间。
  gridTemplateColumns: `repeat(auto-fill, minmax(min(100%, ${currentPageCardSizeOption.value.minWidth}px), 1fr))`,
}))
const allPages = computed<PageItem[]>(() => query.data.value?.items ?? [])
const pages = computed<PageItem[]>(() => allPages.value)
const pageDataState = computed<'loading' | 'empty' | 'error' | 'ready'>(() => {
  if (query.isPending.value || projectQuery.isPending.value) return 'loading'
  if (query.isError.value || projectQuery.isError.value) return 'error'
  return 'ready'
})
const routedPageEntries = computed<RoutedPageEntry[]>(() => {
  return pages.value
    .flatMap((page) => {
      const routeBindings = getSortedRouteBindings(page)
      const duplicateTotal = routeBindings.length

      return routeBindings.map((binding, index) => ({
        key: `${page.id}-${binding.route_id}-${binding.full_path}`,
        page,
        routePath: normalizeRoutePath(binding.full_path),
        routeOrderKey: getRouteBindingOrderKey(binding),
        duplicateIndex: index + 1,
        duplicateTotal,
        isDuplicate: duplicateTotal > 1,
      }))
    })
    .sort((left, right) => {
      const routeOrderCompare = compareNumberTuple(left.routeOrderKey, right.routeOrderKey)
      if (routeOrderCompare !== 0) {
        return routeOrderCompare
      }
      const routePathCompare = left.routePath.localeCompare(right.routePath, 'zh-CN')
      if (routePathCompare !== 0) {
        return routePathCompare
      }
      return left.page.title.localeCompare(right.page.title, 'zh-CN')
    })
})
const unroutedPages = computed<PageItem[]>(() => {
  return pages.value
    .filter((page) => getSortedRouteBindings(page).length === 0)
    .sort((left, right) => left.code.localeCompare(right.code, 'zh-CN', { numeric: true }))
})
const routedPagesForBatch = computed<PageItem[]>(() => {
  const pageMap = new Map<number, PageItem>()
  routedPageEntries.value.forEach((entry) => {
    if (!pageMap.has(entry.page.id)) {
      pageMap.set(entry.page.id, entry.page)
    }
  })
  return [...pageMap.values()]
})
const selectedRoutedPages = computed<PageItem[]>(() => (
  routedPagesForBatch.value.filter(page => selectedRoutedPageIds.value.has(page.id))
))
const selectedUnroutedPages = computed<PageItem[]>(() => (
  unroutedPages.value.filter(page => selectedUnroutedPageIds.value.has(page.id))
))
const isAllRoutedSelected = computed(() => (
  routedPagesForBatch.value.length > 0
  && selectedRoutedPages.value.length === routedPagesForBatch.value.length
))
const isAllUnroutedSelected = computed(() => (
  unroutedPages.value.length > 0
  && selectedUnroutedPages.value.length === unroutedPages.value.length
))
const routedRefreshableScreenshotPages = computed<PageItem[]>(() => (
  routedPagesForBatch.value.filter(isRefreshableScreenshotPage)
))
const unroutedRefreshableScreenshotPages = computed<PageItem[]>(() => (
  unroutedPages.value.filter(isRefreshableScreenshotPage)
))
const routedRefreshableScreenshotCount = computed(() => routedRefreshableScreenshotPages.value.length)
const unroutedRefreshableScreenshotCount = computed(() => unroutedRefreshableScreenshotPages.value.length)

const previewLoading = ref(false)
const exportTemplateDialogVisible = ref(false)
const exportValidationProjectId = ref<number | null>(null)
const exportPackagePending = ref(false)
const batchScreenshotRefreshing = ref(false)
const batchScreenshotRefreshScope = ref<PageBatchScope | null>(null)
const projectBuildDialogVisible = ref(false)
const projectBuildSubmitting = ref(false)
const projectBuildExtraAssetsSaving = ref(false)
const projectBuildResourceIssueCode = ref<string | null>(null)
const projectBuildResourceIssue = ref<ProjectBuildResourceIssueData | null>(null)
const deletingBuildArtifactJobId = ref<number | null>(null)
const downloadingBuildArtifactJobId = ref<number | null>(null)
const projectIdentityDialogVisible = ref(false)
const presentationConfigDialogVisible = ref(false)
const presentationConfigInitialTab = ref<'presentation' | 'slideshow'>('presentation')
const suggestedReferenceAssetsDialogVisible = ref(false)
const suggestedComponentsDialogVisible = ref(false)
const configRevision = ref<number>()
const routeConfigDialogVisible = ref(false)
const archivedPagesDialogVisible = ref(false)
const pageCopyDialogVisible = ref(false)
const batchCopyDialogVisible = ref(false)
const projectIdentitySaving = ref(false)
const presentationConfigSaving = ref(false)
const routeSaving = ref(false)
const pageCopySaving = ref(false)
const batchActionPending = ref<PageBatchAction | null>(null)
const batchScreenshotDownloadProgress = ref<BatchScreenshotDownloadProgress | null>(null)
const pageRoutePendingId = ref<number | null>(null)
const archivingPageId = ref<number | null>(null)
const screenshotPendingPageId = ref<number | null>(null)
const copyingPage = ref<PageItem | null>(null)
const batchCopyPages = ref<PageItem[]>([])
const selectedRoutedPageIds = ref<Set<number>>(new Set())
const selectedUnroutedPageIds = ref<Set<number>>(new Set())
const routedBatchScreenshotDownloadProgressText = computed(() => (
  batchScreenshotDownloadProgress.value?.scope === 'routed' ? batchScreenshotDownloadProgress.value.text : null
))
const unroutedBatchScreenshotDownloadProgressText = computed(() => (
  batchScreenshotDownloadProgress.value?.scope === 'unrouted' ? batchScreenshotDownloadProgress.value.text : null
))

const latestBuildJobQuery = useQuery(
  computed(() => ({
    queryKey: ['project-build-latest', projectId.value],
    queryFn: () => getLatestProjectBuildJob(projectId.value),
    enabled: !!projectId.value,
  })),
)

const buildHistoryQuery = useQuery(
  computed(() => ({
    queryKey: ['project-build-history', projectId.value],
    queryFn: () => listProjectBuildJobs(projectId.value, 20),
    enabled: !!projectId.value && projectBuildDialogVisible.value,
  })),
)

const projectBuildAssetSummaryQuery = useQuery(
  computed(() => ({
    queryKey: ['project-build-assets', projectId.value],
    queryFn: () => getProjectBuildAssetSummary(projectId.value),
    enabled: !!projectId.value && projectBuildDialogVisible.value,
  })),
)

const latestBuildJob = computed<ProjectBuildJob | null>(() => latestBuildJobQuery.data.value ?? null)
const buildHistory = computed(() => buildHistoryQuery.data.value ?? [])
const projectBuildAutomaticAssetNames = computed(() => (
  projectBuildAssetSummaryQuery.data.value?.automatic_asset_names ?? []
))

const dialogVisible = ref(false)
const saving = ref(false)

const form = reactive({
  page_content: '',
  file_type: 'vue' as PageFileType,
  title: '',
  summary: '',
})

const errors = reactive({
  page_content: '',
  title: '',
})

watch(pageCardSize, (nextSize) => {
  persistPageCardSize(nextSize)
})

const savePageMutation = useMutation({
  mutationFn: () =>
    createPage({
      page_content: form.page_content,
      file_type: form.file_type,
      title: form.title,
      summary: form.summary || null,
      status: 'active',
      workspace_id: workspaceId.value,
      project_id: projectId.value,
    }),
})

const archivePageMutation = useMutation({
  mutationFn: (pageId: number) => updatePage(pageId, { status: 'archived' }),
})

/**
 * 更新已加入路由分区单页选择状态。
 * @param pageId 页面 ID
 * @param event 勾选框事件
 */
function handleRoutedPageSelectionChange(pageId: number, event: Event): void {
  updateSelection(selectedRoutedPageIds, pageId, (event.target as HTMLInputElement).checked)
}

/**
 * 更新未加入路由分区单页选择状态。
 * @param pageId 页面 ID
 * @param event 勾选框事件
 */
function handleUnroutedPageSelectionChange(pageId: number, event: Event): void {
  updateSelection(selectedUnroutedPageIds, pageId, (event.target as HTMLInputElement).checked)
}

/**
 * 批量勾选或取消已加入路由分区页面。
 * @param checked 是否全选
 */
function handleRoutedSelectAllChange(checked: boolean): void {
  selectedRoutedPageIds.value = checked
    ? new Set(routedPagesForBatch.value.map(page => page.id))
    : new Set()
}

/**
 * 批量勾选或取消未加入路由分区页面。
 * @param checked 是否全选
 */
function handleUnroutedSelectAllChange(checked: boolean): void {
  selectedUnroutedPageIds.value = checked
    ? new Set(unroutedPages.value.map(page => page.id))
    : new Set()
}

function clearRoutedSelection(): void {
  selectedRoutedPageIds.value = new Set()
}

function clearUnroutedSelection(): void {
  selectedUnroutedPageIds.value = new Set()
}

/**
 * 设置页面预览卡片尺寸，并通过监听器持久化到浏览器缓存。
 * @param size 卡片尺寸档位
 */
function setPageCardSize(size: PageCardSize): void {
  pageCardSize.value = size
}

/**
 * 更新批量截图下载进度，供当前分区工具条展示。
 * @param scope 页面分区
 * @param text 进度文本
 */
function updateBatchScreenshotDownloadProgress(scope: PageBatchScope, text: string): void {
  batchScreenshotDownloadProgress.value = { scope, text }
}

/**
 * 以不可变方式更新指定页面集合的选择状态。
 * @param selectionRef 选择集合 ref
 * @param pageId 页面 ID
 * @param checked 是否选中
 */
function updateSelection(selectionRef: { value: Set<number> }, pageId: number, checked: boolean): void {
  const nextSelection = new Set(selectionRef.value)
  if (checked) {
    nextSelection.add(pageId)
  } else {
    nextSelection.delete(pageId)
  }
  selectionRef.value = nextSelection
}

/**
 * 获取指定分区当前选中的页面集合。
 * @param scope 页面分区
 */
function getSelectedPagesByScope(scope: PageBatchScope): PageItem[] {
  return scope === 'routed' ? selectedRoutedPages.value : selectedUnroutedPages.value
}

/**
 * 获取指定分区需要刷新截图的页面集合。
 * @param scope 页面分区
 */
function getRefreshableScreenshotPagesByScope(scope: PageBatchScope): PageItem[] {
  return scope === 'routed' ? routedRefreshableScreenshotPages.value : unroutedRefreshableScreenshotPages.value
}

/**
 * 手动刷新页面列表与项目详情。
 */
function handleRefreshPages(): void {
  void query.refetch()
  void projectQuery.refetch()
}

function openCreateDialog(): void {
  form.page_content = ''
  form.file_type = 'vue'
  form.title = ''
  form.summary = ''
  errors.page_content = ''
  errors.title = ''
  dialogVisible.value = true
}

async function handleCreate(): Promise<void> {
  let hasError = false
  if (!form.page_content.trim()) {
    errors.page_content = '请输入页面内容'
    hasError = true
  } else {
    errors.page_content = ''
  }
  if (!form.title.trim()) {
    errors.title = '请输入标题'
    hasError = true
  } else {
    errors.title = ''
  }
  if (hasError) {
    return
  }

  saving.value = true
  try {
    const newPage = await savePageMutation.mutateAsync()
    await queryClient.invalidateQueries({ queryKey: ['pages-by-project', projectId.value] })
    dialogVisible.value = false
    Message.success('页面节点注入成功。')
    goToPage(newPage.id)
  } catch (error) {
    Message.error(getErrorMessage(error, '注入失败。'))
  } finally {
    saving.value = false
  }
}

function goToPage(id: number): void {
  router.push(buildPageDetailPath(workspaceId.value, projectId.value, id))
}

/**
 * 返回当前项目所属工作空间首页。
 */
function goToWorkspaceHome(): void {
  void router.push(buildWorkspaceHomePath(workspaceId.value))
}

/**
 * 接收智能体项目页面或路由变更事件，刷新列表和项目头部信息。
 */
function handleGlobalAgentProjectPagesUpdated(event: Event): void {
  const detail = (event as CustomEvent<AgentProjectPagesMutationDetail>).detail
  if (detail?.workspaceId && detail.workspaceId !== workspaceId.value) return
  if (detail?.projectId && detail.projectId !== projectId.value) return
  void refreshProjectPagesAfterAgentMutation(detail)
}

/**
 * 接收智能体项目配置变更事件，刷新当前项目详情。
 */
function handleGlobalAgentProjectUpdated(event: Event): void {
  const detail = (event as CustomEvent<AgentProjectPagesMutationDetail>).detail
  if (detail?.workspaceId && detail.workspaceId !== workspaceId.value) return
  if (detail?.projectId && detail.projectId !== projectId.value) return
  void refreshProjectAfterAgentMutation()
}

/**
 * 批量刷新页面列表相关查询；创建页成功时直接进入新页面详情。
 * @param detail 智能体工具写回事件详情
 */
async function refreshProjectPagesAfterAgentMutation(detail?: AgentProjectPagesMutationDetail): Promise<void> {
  await Promise.all([
    query.refetch(),
    projectQuery.refetch(),
    queryClient.invalidateQueries({ queryKey: ['pages-by-project', projectId.value] }),
    queryClient.invalidateQueries({ queryKey: ['project', projectId.value] }),
  ])
  if (detail?.toolName === 'create_project_page' && detail.pageId) {
    goToPage(detail.pageId)
  }
}

/**
 * 刷新项目详情查询，供项目级智能体写入后同步页面头部和配置弹窗。
 */
async function refreshProjectAfterAgentMutation(): Promise<void> {
  await Promise.all([
    projectQuery.refetch(),
    queryClient.invalidateQueries({ queryKey: ['project', projectId.value] }),
  ])
}

/**
 * 打开页面复制到项目弹窗。
 * @param page 待复制页面
 */
function openPageCopyDialog(page: PageItem): void {
  copyingPage.value = page
  pageCopyDialogVisible.value = true
}

/**
 * 调用后端复制页面，成功后跳转目标项目的新页面详情。
 * @param payload 页面复制配置
 */
async function handlePageCopySubmit(payload: PageCopyToProjectPayload): Promise<void> {
  if (!copyingPage.value) {
    return
  }

  pageCopySaving.value = true
  try {
    const copiedPage = await copyPageToProject(copyingPage.value.id, payload)
    const nextProjectId = copiedPage.project_id ?? payload.target_project_id
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: ['pages-by-project', projectId.value] }),
      queryClient.invalidateQueries({ queryKey: ['pages-by-project', nextProjectId] }),
      queryClient.invalidateQueries({ queryKey: ['project', nextProjectId] }),
    ])
    pageCopyDialogVisible.value = false
    copyingPage.value = null
    Message.success('页面已复制到目标项目。')
    void router.push(buildPageDetailPath(workspaceId.value, nextProjectId, copiedPage.id))
  } catch (error) {
    Message.error(getErrorMessage(error, '复制页面失败。'))
  } finally {
    pageCopySaving.value = false
  }
}

/**
 * 打开批量复制弹窗，复制范围取当前分区已选页面。
 * @param scope 页面分区
 */
function openBatchCopyDialog(scope: PageBatchScope): void {
  const selectedPages = getSelectedPagesByScope(scope)
  if (selectedPages.length === 0) {
    Message.warning('请先选择页面。')
    return
  }
  batchCopyPages.value = selectedPages
  batchCopyDialogVisible.value = true
}

/**
 * 批量调用页面复制接口；标题、摘要和路由片段由后端按源页面和新编码处理。
 * @param payload 批量复制配置
 */
async function handleBatchCopySubmit(payload: PageCopyToProjectPayload): Promise<void> {
  if (batchCopyPages.value.length === 0 || batchActionPending.value !== null) {
    return
  }

  batchActionPending.value = 'copy'
  let succeededCount = 0
  let firstErrorMessage = ''
  try {
    for (const page of batchCopyPages.value) {
      try {
        await copyPageToProject(page.id, {
          target_project_id: payload.target_project_id,
          route_placement: payload.route_placement ?? 'none',
          parent_route_id: payload.parent_route_id ?? null,
          route: null,
        })
        succeededCount += 1
      } catch (error) {
        firstErrorMessage ||= getErrorMessage(error, `复制「${page.title}」失败。`)
      }
    }

    await refreshPageListCaches(payload.target_project_id)
    batchCopyDialogVisible.value = false
    batchCopyPages.value = []
    clearRoutedSelection()
    clearUnroutedSelection()
    showBatchResultMessage('复制', succeededCount, firstErrorMessage)
  } finally {
    batchActionPending.value = null
  }
}

/**
 * 将未加入路由的已选页面批量追加为顶层路由。
 */
async function handleBatchAddToRoute(): Promise<void> {
  if (!projectDetails.value || selectedUnroutedPages.value.length === 0 || batchActionPending.value !== null) {
    return
  }

  batchActionPending.value = 'add-route'
  try {
    const routeTree = await getProjectRoutes(projectDetails.value.id)
    let nextRoutes = mapRouteTreeToWriteItems(routeTree.routes)
    selectedUnroutedPages.value.forEach((page) => {
      nextRoutes = appendRootPageRoute(nextRoutes, page)
    })
    await replaceProjectRoutes(projectDetails.value.id, { routes_revision: routeTree.routes_revision, routes: nextRoutes })
    await refreshPageListCaches()
    Message.success(`已将 ${selectedUnroutedPages.value.length} 个页面加入项目路由。`)
    clearUnroutedSelection()
  } catch (error) {
    Message.error(getErrorMessage(error, '批量加入路由失败。'))
  } finally {
    batchActionPending.value = null
  }
}

/**
 * 将已加入路由的选中页面从项目路由树中移出。
 */
async function handleBatchRemoveFromRoute(): Promise<void> {
  if (!projectDetails.value || selectedRoutedPages.value.length === 0 || batchActionPending.value !== null) {
    return
  }

  const confirmed = await createConfirm(
    `确定将选中的 ${selectedRoutedPages.value.length} 个页面移出项目路由吗？页面本身不会被归档。`,
    '批量移出路由',
  )
  if (!confirmed) {
    return
  }

  batchActionPending.value = 'remove-route'
  try {
    const selectedPageIds = new Set(selectedRoutedPages.value.map(page => page.id))
    const routeTree = await getProjectRoutes(projectDetails.value.id)
    const nextRoutes = removePagesFromProjectRoutes(mapRouteTreeToWriteItems(routeTree.routes), selectedPageIds)
    await replaceProjectRoutes(projectDetails.value.id, { routes_revision: routeTree.routes_revision, routes: nextRoutes })
    await refreshPageListCaches()
    Message.success(`已将 ${selectedPageIds.size} 个页面移出项目路由。`)
    clearRoutedSelection()
  } catch (error) {
    Message.error(getErrorMessage(error, '批量移出路由失败。'))
  } finally {
    batchActionPending.value = null
  }
}

/**
 * 为当前分区已选页面下载截图；若存在缺失或旧截图，先刷新到最新版本。
 * @param scope 页面分区
 */
async function handleBatchDownloadScreenshots(scope: PageBatchScope): Promise<void> {
  const selectedPages = getSelectedPagesByScope(scope)
  if (selectedPages.length === 0 || batchActionPending.value !== null) {
    return
  }

  batchActionPending.value = 'download-screenshot'
  const downloadablePages: PageItem[] = []
  let refreshedCount = 0
  let firstErrorMessage = ''
  try {
    updateBatchScreenshotDownloadProgress(scope, `检查截图 0/${selectedPages.length}`)
    for (const [index, page] of selectedPages.entries()) {
      let latestPage = page
      try {
        if (isRefreshableScreenshotPage(page)) {
          updateBatchScreenshotDownloadProgress(scope, `刷新截图 ${index + 1}/${selectedPages.length}`)
          latestPage = await savePageScreenshot(page.id)
          refreshedCount += 1
        } else {
          updateBatchScreenshotDownloadProgress(scope, `检查截图 ${index + 1}/${selectedPages.length}`)
        }
      } catch (error) {
        firstErrorMessage ||= getErrorMessage(error, `更新「${page.title}」截图失败。`)
        continue
      }

      if (!isDownloadableLatestScreenshotPage(latestPage)) {
        firstErrorMessage ||= buildScreenshotNotReadyMessage(latestPage)
        continue
      }

      downloadablePages.push(latestPage)
    }

    if (refreshedCount > 0) {
      await refreshPageListCaches()
    }

    if (firstErrorMessage || downloadablePages.length !== selectedPages.length) {
      Message.warning(`批量下载截图已停止：${firstErrorMessage || '存在页面截图尚未就绪。'}`)
      return
    }

    updateBatchScreenshotDownloadProgress(scope, `打包下载 ${downloadablePages.length} 个截图`)
    await downloadPageScreenshotsArchive(downloadablePages.map(page => page.id))
    Message.success(refreshedCount > 0
      ? `已更新 ${refreshedCount} 个页面截图，并下载包含 ${downloadablePages.length} 个截图的压缩包。`
      : `已下载包含 ${downloadablePages.length} 个页面截图的压缩包。`)
  } finally {
    batchScreenshotDownloadProgress.value = null
    batchActionPending.value = null
  }
}

/**
 * 为指定页面分区中缺失或过期的页面批量刷新截图。
 * @param scope 页面分区
 */
async function handleRefreshSectionPageScreenshots(scope: PageBatchScope): Promise<void> {
  const targetPages = getRefreshableScreenshotPagesByScope(scope)
  if (targetPages.length === 0 || batchScreenshotRefreshing.value) {
    return
  }

  batchScreenshotRefreshing.value = true
  batchScreenshotRefreshScope.value = scope
  try {
    const group = await batchRefreshPageScreenshotJobs(projectId.value)
    if (group.requested_count === 0) {
      Message.info('当前分区没有需要刷新的页面截图。')
      return
    }
    const completedGroup = await waitForPageScreenshotJobGroup(group.job_group_id)
    await refreshPageListCaches()
    const succeededCount = completedGroup.succeeded_count + completedGroup.skipped_count
    const firstErrorMessage = completedGroup.failures[0]?.detail ?? ''
    showBatchResultMessage('截图', succeededCount, firstErrorMessage)
  } catch (error) {
    Message.error(getErrorMessage(error, '批量刷新截图失败。'))
  } finally {
    batchScreenshotRefreshing.value = false
    batchScreenshotRefreshScope.value = null
  }
}

/**
 * 批量归档当前分区已选页面。
 * @param scope 页面分区
 */
async function handleBatchArchivePages(scope: PageBatchScope): Promise<void> {
  const selectedPages = getSelectedPagesByScope(scope)
  if (selectedPages.length === 0 || batchActionPending.value !== null) {
    return
  }

  const confirmed = await createConfirm(`确定归档选中的 ${selectedPages.length} 个页面吗？`, '批量归档页面')
  if (!confirmed) {
    return
  }

  batchActionPending.value = 'archive'
  let succeededCount = 0
  let firstErrorMessage = ''
  try {
    for (const page of selectedPages) {
      try {
        await updatePage(page.id, { status: 'archived' })
        succeededCount += 1
      } catch (error) {
        firstErrorMessage ||= getErrorMessage(error, `归档「${page.title}」失败。`)
      }
    }
    await refreshPageListCaches()
    clearSelectionByScope(scope)
    showBatchResultMessage('归档', succeededCount, firstErrorMessage)
  } finally {
    batchActionPending.value = null
  }
}

/**
 * 按分区清空选择状态。
 * @param scope 页面分区
 */
function clearSelectionByScope(scope: PageBatchScope): void {
  if (scope === 'routed') {
    clearRoutedSelection()
    return
  }
  clearUnroutedSelection()
}

/**
 * 刷新当前项目页面缓存，并在复制场景下刷新目标项目页面缓存。
 * @param targetProjectId 可选目标项目 ID
 */
async function refreshPageListCaches(targetProjectId?: number): Promise<void> {
  const tasks = [
    queryClient.invalidateQueries({ queryKey: ['pages-by-project', projectId.value] }),
    queryClient.invalidateQueries({ queryKey: ['project', projectId.value] }),
  ]
  if (targetProjectId && targetProjectId !== projectId.value) {
    tasks.push(
      queryClient.invalidateQueries({ queryKey: ['pages-by-project', targetProjectId] }),
      queryClient.invalidateQueries({ queryKey: ['project', targetProjectId] }),
    )
  }
  await Promise.all(tasks)
}

/**
 * 将页面移入归档列表。
 * @param page 待归档页面
 */
async function handleArchivePage(page: PageItem): Promise<void> {
  const confirmed = await createConfirm(`归档后页面将从当前列表移入“归档页面”，确定归档「${page.title}」吗？`, '归档页面')
  if (!confirmed || archivingPageId.value === page.id) {
    return
  }

  archivingPageId.value = page.id
  try {
    await archivePageMutation.mutateAsync(page.id)
    await queryClient.invalidateQueries({ queryKey: ['pages-by-project', projectId.value] })
    Message.success('页面已归档。')
  } catch (error) {
    Message.error(getErrorMessage(error, '归档页面失败。'))
  } finally {
    archivingPageId.value = null
  }
}

/**
 * 触发后端为指定页面重新生成截图，并在完成后刷新列表中的截图地址。
 * @param page 待截图的页面资源
 */
async function handleSavePageScreenshot(page: PageItem): Promise<void> {
  if (screenshotPendingPageId.value !== null || batchScreenshotRefreshing.value) {
    return
  }

  screenshotPendingPageId.value = page.id
  try {
    await savePageScreenshot(page.id)
    await queryClient.invalidateQueries({ queryKey: ['pages-by-project', projectId.value] })
    Message.success(`「${page.title}」截图已更新。`)
  } catch (error) {
    Message.error(getErrorMessage(error, '更新页面截图失败。'))
  } finally {
    screenshotPendingPageId.value = null
  }
}

/**
 * 打开项目构建中心弹窗。
 */
function openBuildDialog(): void {
  projectBuildResourceIssueCode.value = null
  projectBuildResourceIssue.value = null
  configRevision.value = projectDetails.value?.config_revision
  projectBuildDialogVisible.value = true
  void projectBuildAssetSummaryQuery.refetch()
}

function openProjectIdentityDialog(): void {
  configRevision.value = projectDetails.value?.config_revision
  projectIdentityDialogVisible.value = true
}

function openPresentationConfigDialog(): void {
  presentationConfigInitialTab.value = 'presentation'
  configRevision.value = projectDetails.value?.config_revision
  presentationConfigDialogVisible.value = true
}

/**
 * 从页面结构的项目默认摘要跳到项目设置放映分区。
 */
function handleRouteOpenProjectSettings(): void {
  presentationConfigInitialTab.value = 'slideshow'
  configRevision.value = projectDetails.value?.config_revision
  presentationConfigDialogVisible.value = true
}

/**
 * 从项目设置跳到页面结构。
 */
function handlePresentationOpenRouteConfig(): void {
  routeConfigDialogVisible.value = true
}

function openSuggestedReferenceAssetsDialog(): void {
  suggestedReferenceAssetsDialogVisible.value = true
}

function openSuggestedComponentsDialog(): void {
  suggestedComponentsDialogVisible.value = true
}

function openRouteConfigDialog(): void {
  routeConfigDialogVisible.value = true
}

/**
 * 项目建议资源保存后刷新相关缓存。
 * @param items 最新建议资源列表
 */
async function handleProjectSuggestedReferenceAssetsSaved(items: ProjectSuggestedReferenceAssetItem[]): Promise<void> {
  void items
  await queryClient.invalidateQueries({ queryKey: ['project-suggested-reference-assets', projectId.value] })
}

/**
 * 项目建议组件保存后刷新相关缓存，供 AI 工具上下文和其它视图复用。
 * @param items 最新建议组件摘要
 */
async function handleProjectSuggestedComponentsSaved(items: SuggestedComponentItem[]): Promise<void> {
  void items
  await queryClient.invalidateQueries({ queryKey: ['project-suggested-components', projectId.value] })
}

/**
 * 从页面卡片直接追加顶层页面路由。
 * @param page 待加入路由的页面
 */
async function handleAddPageToRoute(page: PageItem): Promise<void> {
  if (!projectDetails.value || pageRoutePendingId.value === page.id) {
    return
  }

  pageRoutePendingId.value = page.id
  try {
    const routeTree = await getProjectRoutes(projectDetails.value.id)
    const nextRoutes = appendRootPageRoute(mapRouteTreeToWriteItems(routeTree.routes), page)
    await replaceProjectRoutes(projectDetails.value.id, { routes_revision: routeTree.routes_revision, routes: nextRoutes })
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: ['pages-by-project', projectId.value] }),
      queryClient.invalidateQueries({ queryKey: ['project', projectId.value] }),
    ])
    Message.success(`已将「${page.title}」加入项目路由。`)
  } catch (error) {
    Message.error(getErrorMessage(error, '加入项目路由失败。'))
  } finally {
    pageRoutePendingId.value = null
  }
}

/**
 * 更新项目名称与描述，并同步刷新项目页头信息与项目列表缓存。
 * @param payload 项目基础信息
 */
async function handleProjectIdentityUpdate(payload: { name: string; description: string | null }): Promise<void> {
  if (!projectDetails.value) {
    return
  }

  projectIdentitySaving.value = true
  try {
    await updateProject(projectDetails.value.id, { ...payload, config_revision: configRevision.value })
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: ['project', projectId.value] }),
      queryClient.invalidateQueries({ queryKey: ['projects-by-ws', workspaceId.value] }),
    ])
    projectIdentityDialogVisible.value = false
    Message.success('项目基础信息已同步。')
  } catch (error) {
    Message.error(getErrorMessage(error, '更新项目基础信息失败。'))
  } finally {
    projectIdentitySaving.value = false
  }
}

/**
 * 保存项目设置。
 * @param payload 项目设置
 */
async function handlePresentationConfigSave(payload: {
  page_width: number
  page_height: number
  base_font_size: string
  icon_default_stroke_width: number
  show_pdf_export_button: boolean
  menu_mode: ProjectMenuMode
  theme_key: string | null
  style_spec_markdown: string
  slideshow: SlideshowSettings
  audio_settings?: ProjectAudioSettings
  source_style_id?: number | null
}): Promise<void> {
  if (!projectDetails.value) {
    return
  }

  presentationConfigSaving.value = true
  try {
    await updateProject(projectDetails.value.id, { ...payload, config_revision: configRevision.value })
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: ['project', projectId.value] }),
      queryClient.invalidateQueries({ queryKey: ['projects-by-ws', workspaceId.value] }),
    ])
    presentationConfigDialogVisible.value = false
    Message.success('项目设置已保存。')
  } catch (error) {
    Message.error(getErrorMessage(error, '保存项目设置失败。'))
  } finally {
    presentationConfigSaving.value = false
  }
}

/**
 * 覆盖保存项目路由树，并刷新页面列表中的路由绑定状态。
 * 若携带 entryRoute，保存成功后按该页生成新的只读放映快照。
 * @param payload 最新路由树与可选放映入口
 */
async function handleRouteSave(payload: {
  routes_revision?: number
  routes: ProjectRouteItemWrite[]
  entryRoute?: string | null
}): Promise<void> {
  if (!projectDetails.value) {
    return
  }

  const projectIdValue = projectDetails.value.id
  const presentationWindow = payload.entryRoute ? preopenProjectPresentationWindow() : null
  routeSaving.value = true
  try {
    await replaceProjectRoutes(projectIdValue, { routes_revision: payload.routes_revision, routes: payload.routes })
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: ['pages-by-project', projectId.value] }),
      queryClient.invalidateQueries({ queryKey: ['project', projectId.value] }),
    ])
    routeConfigDialogVisible.value = false
    Message.success('页面结构已保存。')
  } catch (error) {
    if (presentationWindow && !presentationWindow.closed) {
      presentationWindow.close()
    }
    Message.error(getErrorMessage(error, '保存页面结构失败。'))
    return
  } finally {
    routeSaving.value = false
  }

  if (!payload.entryRoute) {
    return
  }
  try {
    await openProjectPresentation(
      { projectId: projectIdValue, entryRoute: payload.entryRoute },
      presentationWindow,
    )
  } catch (error) {
    Message.error(getErrorMessage(error, '页面结构已保存，但打开放映失败。'))
  }
}

/**
 * 从首页开始项目放映，生成新的只读快照并在新标签页打开。
 */
async function handlePreviewProject(): Promise<void> {
  if (!projectDetails.value) {
    return
  }

  previewLoading.value = true
  try {
    await openProjectPresentation({ projectId: projectDetails.value.id })
  } catch (error) {
    Message.error(getErrorMessage(error, '生成项目放映失败。'))
  } finally {
    previewLoading.value = false
  }
}

/**
 * 刷新最近构建状态与构建历史列表。
 */
async function handleBuildHistoryRefresh(): Promise<void> {
  await Promise.all([
    latestBuildJobQuery.refetch(),
    buildHistoryQuery.refetch(),
  ])
}

/**
 * 下载指定构建任务的 ZIP 产物。
 * @param job 构建任务
 */
async function handleBuildArtifactDownload(job: ProjectBuildJob): Promise<void> {
  if (!projectDetails.value || !canDownloadProjectBuildArtifact(job)) {
    return
  }
  // 预检请求仍在飞行时忽略重复点击：下载本身由浏览器接管，无法中途取消。
  if (downloadingBuildArtifactJobId.value !== null) {
    return
  }

  downloadingBuildArtifactJobId.value = job.id
  try {
    await downloadProjectBuildArtifact(projectDetails.value.id, job.id)
  } catch (error) {
    Message.error(getErrorMessage(error, '下载构建产物失败。'))
  } finally {
    downloadingBuildArtifactJobId.value = null
  }
}

/**
 * 在新标签页打开指定构建任务的私有受保护产物入口。
 * @param job 构建任务
 */
async function handleBuildArtifactOpen(job: ProjectBuildJob): Promise<void> {
  if (!canOpenProjectBuildArtifact(job) || !projectDetails.value) {
    return
  }

  // 同步用户手势内预先创建新窗口，规避浏览器异步网络请求后因缺少激活而静默拦截弹窗
  const targetWindow = window.open('about:blank', '_blank')
  if (targetWindow) {
    targetWindow.opener = null
  }

  try {
    const access = await getProjectBuildJobAccess(projectDetails.value.id, job.id)
    if (access.browse_url && targetWindow) {
      targetWindow.location.href = access.browse_url
    } else if (targetWindow) {
      targetWindow.close()
    }
  } catch (error) {
    if (targetWindow) {
      targetWindow.close()
    }
    Message.error(getErrorMessage(error, '获取构建产物浏览授权失败。'))
  }
}

/**
 * 确认并删除指定任务的构建产物，同时保留构建历史。
 * @param job 构建任务
 */
async function handleBuildArtifactDelete(job: ProjectBuildJob): Promise<void> {
  if (!projectDetails.value || !job.artifact_storage_key) {
    return
  }

  const confirmed = await createConfirm(
    `确认删除构建任务 #${job.id} 的产物吗？删除后将无法在线打开或下载，但构建历史仍会保留。`,
    '删除构建产物',
    { dangerous: true, confirmLabel: '删除' },
  )
  if (!confirmed) {
    return
  }

  deletingBuildArtifactJobId.value = job.id
  try {
    await deleteProjectBuildArtifact(projectDetails.value.id, job.id)
    await handleBuildHistoryRefresh()
    Message.success('构建产物已删除。')
  } catch (error) {
    Message.error(getErrorMessage(error, '删除构建产物失败。'))
  } finally {
    deletingBuildArtifactJobId.value = null
  }
}

/**
 * 提交整项目构建任务，并回读一次任务详情。
 * @param payload 构建参数
 */
async function handleProjectBuildSubmit(payload: ProjectBuildSubmitPayload): Promise<void> {
  if (!projectDetails.value) {
    return
  }

  projectBuildSubmitting.value = true
  try {
    projectBuildResourceIssueCode.value = null
    projectBuildResourceIssue.value = null
    const extraAssetNames = normalizeProjectBuildExtraAssetNames(payload.extra_asset_names)
    const extraAssetsChanged = !isSameStringArray(
      extraAssetNames,
      getSavedProjectBuildExtraAssetNames(projectDetails.value?.build_extra_assets_json?.asset_names),
    )
    if (extraAssetsChanged) {
      await saveProjectBuildExtraAssetsConfig(extraAssetNames)
    }

    const createdJob = await createProjectBuildJob(projectDetails.value.id, { base_url: payload.base_url })
    const latestJob = await getProjectBuildJob(createdJob.id)
    queryClient.setQueryData(['project-build-latest', projectId.value], latestJob)
    queryClient.setQueryData<ProjectBuildJob[]>(['project-build-history', projectId.value], (previous) => {
      const nextItems = [latestJob, ...(previous ?? []).filter((item) => item.id !== latestJob.id)]
      return nextItems.slice(0, 20)
    })
    projectBuildDialogVisible.value = false
    Message.success(extraAssetsChanged ? '额外构建资源已保存，构建任务已提交。' : '构建任务已提交。')
  } catch (error) {
    if (handleProjectBuildResourceError(error)) {
      return
    }
    Message.error(getErrorMessage(error, '提交构建任务失败。'))
  } finally {
    projectBuildSubmitting.value = false
  }
}

/**
 * 识别构建资源错误，并保留弹窗展示可操作修复面板。
 * @param error 接口错误
 */
function handleProjectBuildResourceError(error: unknown): boolean {
  const code = getErrorCode(error)
  if (!code || !['PROJECT_BUILD_DYNAMIC_ASSET_REFERENCE', 'PROJECT_BUILD_ASSET_MISSING'].includes(code)) {
    return false
  }
  projectBuildResourceIssueCode.value = code
  projectBuildResourceIssue.value = getErrorData<ProjectBuildResourceIssueData>(error)
  Message.error(getErrorMessage(error, '构建资源配置不完整。'))
  return true
}

/**
 * 保存项目额外构建资源 JSON。
 * @param assetNames 需要保存的资源名列表
 */
async function handleProjectBuildExtraAssetsSave(assetNames: string[]): Promise<void> {
  if (!projectDetails.value) {
    return
  }

  try {
    await saveProjectBuildExtraAssetsConfig(normalizeProjectBuildExtraAssetNames(assetNames))
    Message.success('额外构建资源已保存，可重新发起构建。')
  } catch (error) {
    Message.error(getErrorMessage(error, '保存额外构建资源失败。'))
  }
}

/**
 * 保存项目额外构建资源配置，并刷新依赖项目与资源摘要的缓存。
 * @param assetNames 已归一化的资源名列表
 */
async function saveProjectBuildExtraAssetsConfig(assetNames: string[]): Promise<void> {
  if (!projectDetails.value) {
    return
  }

  projectBuildExtraAssetsSaving.value = true
  try {
    const updatedProject = await updateProject(projectDetails.value.id, {
      config_revision: configRevision.value,
      build_extra_assets_json: {
        asset_names: assetNames,
      },
    })
    configRevision.value = updatedProject.config_revision
    queryClient.setQueryData(['project', projectId.value], updatedProject)
    await queryClient.invalidateQueries({ queryKey: ['projects-by-ws', workspaceId.value] })
    await queryClient.invalidateQueries({ queryKey: ['project-build-assets', projectId.value] })
  } finally {
    projectBuildExtraAssetsSaving.value = false
  }
}

onMounted(() => {
  window.addEventListener('agent:project-pages-updated', handleGlobalAgentProjectPagesUpdated)
  window.addEventListener('agent:project-updated', handleGlobalAgentProjectUpdated)
})

onUnmounted(() => {
  window.removeEventListener('agent:project-pages-updated', handleGlobalAgentProjectPagesUpdated)
  window.removeEventListener('agent:project-updated', handleGlobalAgentProjectUpdated)
})
</script>

<style scoped>
.project-identity-action {
  display: inline-flex;
  height: 1.625rem;
  width: 1.625rem;
  align-items: center;
  justify-content: center;
  border-radius: 0.5rem;
  border: 1px solid rgb(var(--ui-border));
  background: rgb(var(--ui-surface-hover));
  color: rgb(var(--ui-text-muted));
  transition: all 0.2s ease;
}

.project-identity-action:hover {
  border-color: rgb(var(--ui-accent-ring));
  background: rgb(var(--ui-surface-selected));
  color: rgb(var(--ui-accent));
}
</style>

