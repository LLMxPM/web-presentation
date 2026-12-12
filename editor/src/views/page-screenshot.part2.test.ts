/**
 * 文件功能：验证页面截图在列表展示和详情页保存流程中的关键交互。
 */
import { defineComponent, h, onMounted, ref } from 'vue'
import { render, fireEvent, screen, waitFor } from '@testing-library/vue'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import PagesView from '@/views/PagesView.vue'
import PageDetailView from '@/views/PageDetailView.vue'
import { agentSidebarExpandedKey } from '@/composables/agent-sidebar-state'
import { useAuthStore } from '@/stores/auth'

const routeState = {
  params: {
    workspaceId: '11',
    projectId: '21',
    pageId: '31',
  },
}

const pushMock = vi.fn()
const backMock = vi.fn()

const listPagesMock = vi.fn()
const listProjectsMock = vi.fn()
const getWorkspaceMock = vi.fn()
const getPageMock = vi.fn()
const getProjectMock = vi.fn()
const listPageVersionsMock = vi.fn()
const getPageCurrentComponentIndexMock = vi.fn()
const updatePageMock = vi.fn()
const updateProjectMock = vi.fn()
const getProjectRoutesMock = vi.fn()
const replaceProjectRoutesMock = vi.fn()
const copyPageToProjectMock = vi.fn()
const savePageScreenshotMock = vi.fn()
const batchRefreshPageScreenshotJobsMock = vi.fn()
const waitForPageScreenshotJobGroupMock = vi.fn()
const downloadPageScreenshotsArchiveMock = vi.fn()
const createProjectPreviewArtifactMock = vi.fn()
const restorePageVersionMock = vi.fn()
const createPageVisualEditPreviewArtifactMock = vi.fn()
const applyPageVisualEditOperationsMock = vi.fn()
const messageSuccessMock = vi.fn()
const messageErrorMock = vi.fn()
const messageInfoMock = vi.fn()
const messageWarningMock = vi.fn()
const createConfirmMock = vi.fn().mockResolvedValue(true)
const anchorClickMock = vi.fn()

const defaultProjectConfigs = {
  page_width: 1600,
  page_height: 900,
  base_font_size: '20px',
  icon_default_stroke_width: 2,
  show_pdf_export_button: true,
  menu_mode: 'preview',
  theme_key: 'lightblue',
  style_spec_markdown: '',
}

vi.mock('vue-router', () => ({
  onBeforeRouteLeave: vi.fn(),
  onBeforeRouteUpdate: vi.fn(),
  useRoute: () => routeState,
  useRouter: () => ({
    push: pushMock,
    back: backMock,
  }),
  RouterLink: defineComponent({
    name: 'RouterLinkStub',
    props: {
      to: {
        type: String,
        required: false,
        default: '',
      },
    },
    setup(props, { slots }) {
      return () => h('a', { href: props.to }, slots.default?.())
    },
  }),
}))

vi.mock('@/api/catalog', () => ({
  listPages: (...args: unknown[]) => listPagesMock(...args),
  listProjects: (...args: unknown[]) => listProjectsMock(...args),
  getWorkspace: (...args: unknown[]) => getWorkspaceMock(...args),
  getPage: (...args: unknown[]) => getPageMock(...args),
  getProject: (...args: unknown[]) => getProjectMock(...args),
  listPageVersions: (...args: unknown[]) => listPageVersionsMock(...args),
  getPageCurrentComponentIndex: (...args: unknown[]) => getPageCurrentComponentIndexMock(...args),
  getProjectRoutes: (...args: unknown[]) => getProjectRoutesMock(...args),
  replaceProjectRoutes: (...args: unknown[]) => replaceProjectRoutesMock(...args),
  copyPageToProject: (...args: unknown[]) => copyPageToProjectMock(...args),
  updatePage: (...args: unknown[]) => updatePageMock(...args),
  updateProject: (...args: unknown[]) => updateProjectMock(...args),
  savePageScreenshot: (...args: unknown[]) => savePageScreenshotMock(...args),
  batchRefreshPageScreenshotJobs: (...args: unknown[]) => batchRefreshPageScreenshotJobsMock(...args),
  waitForPageScreenshotJobGroup: (...args: unknown[]) => waitForPageScreenshotJobGroupMock(...args),
  downloadPageScreenshotsArchive: (...args: unknown[]) => downloadPageScreenshotsArchiveMock(...args),
  createPageSnapshot: vi.fn(),
  getPageVersionContent: vi.fn(),
  restorePageVersion: (...args: unknown[]) => restorePageVersionMock(...args),
  createPage: vi.fn(),
}))

vi.mock('@/api/preview', () => ({
  createProjectPreviewArtifact: (...args: unknown[]) => createProjectPreviewArtifactMock(...args),
  createPageVersionPreviewArtifact: vi.fn(),
}))

vi.mock('@/api/page-visual-edit', () => ({
  createPageVisualEditPreviewArtifact: (...args: unknown[]) => createPageVisualEditPreviewArtifactMock(...args),
  applyPageVisualEditOperations: (...args: unknown[]) => applyPageVisualEditOperationsMock(...args),
}))

vi.mock('@/utils/message', () => ({
  Message: {
    success: (...args: unknown[]) => messageSuccessMock(...args),
    error: (...args: unknown[]) => messageErrorMock(...args),
    info: (...args: unknown[]) => messageInfoMock(...args),
    warning: (...args: unknown[]) => messageWarningMock(...args),
  },
  createConfirm: (...args: unknown[]) => createConfirmMock(...args),
}))

vi.mock('@/components/editor/MonacoCodeEditor.vue', () => ({
  default: defineComponent({
    name: 'MonacoCodeEditorStub',
    props: {
      modelValue: {
        type: String,
        required: false,
        default: '',
      },
    },
    emits: ['update:modelValue', 'dirty-change', 'ready'],
    setup(props, { emit }) {
      onMounted(() => {
        emit('ready', {
          markClean: vi.fn(() => emit('dirty-change', false)),
        })
      })

      function markDirty() {
        emit('update:modelValue', `${props.modelValue}<section>dirty</section>`)
        emit('dirty-change', true)
      }

      return () => h('div', [
        h('button', { type: 'button', onClick: markDirty }, 'monaco-mark-dirty'),
      ])
    },
  }),
}))

vi.mock('@/components/editor/MonacoDiffViewer.vue', () => ({
  default: defineComponent({
    name: 'MonacoDiffViewerStub',
    setup() {
      return () => h('div', 'diff-viewer')
    },
  }),
}))

vi.mock('@/components/agent/AgentConversationPanel.vue', () => ({
  default: defineComponent({
    name: 'AgentConversationPanelStub',
    setup() {
      return () => h('div', 'agent-assistant-stub')
    },
  }),
}))

function createTestingRenderOptions(agentSidebarExpanded = false) {
  const queryClient = new QueryClient({
    defaultOptions: {
      queries: {
        retry: false,
      },
      mutations: {
        retry: false,
      },
    },
  })
  const pinia = createPinia()
  setActivePinia(pinia)
  const authStore = useAuthStore()
  authStore.user = {
    id: 1,
    username: 'admin',
    display_name: '平台系统管理员',
    role: 'platform_admin',
    status: 'active',
    last_login_at: null,
    preview_size_presets: [],
  }

  return {
    global: {
      plugins: [
        pinia,
        [VueQueryPlugin, { queryClient }] as [typeof VueQueryPlugin, { queryClient: QueryClient }],
      ],
      stubs: {
        teleport: true,
        'router-link': true,
      },
      provide: {
        [agentSidebarExpandedKey as symbol]: ref(agentSidebarExpanded),
      },
    },
  }
}

function createPageDetailPayload(overrides: Record<string, unknown> = {}) {
  return {
    id: 31,
    code: 'PG202604020001',
    page_content: '<template><SalesCard /><Icon name="home" /></template>',
    current_version_no: 1,
    file_type: 'vue',
    title: '页面详情',
    summary: '摘要',
    speaker_notes: null,
    status: 'active',
    workspace_id: 11,
    workspace_name: '工作空间 A',
    project_id: 21,
    project_name: '项目 A',
    created_at: '2026-04-02T10:00:00Z',
    updated_at: '2026-04-02T10:00:00Z',
    created_by: 1,
    updated_by: 1,
    screenshot_url: null,
    screenshot_version_no: null,
    screenshot_config_hash: null,
    screenshot_is_latest: false,
    screenshot_updated_at: null,
    is_in_project_route: false,
    route_bindings: [],
    ...overrides,
  }
}

function createPageListPayload(overrides: Record<string, unknown> = {}) {
  return createPageDetailPayload({
    screenshot_config_hash: null,
    ...overrides,
  })
}

/** 创建 PageDetailView 可视化入口测试用 artifact。 */
function createVisualEditArtifact(versionNo: number) {
  const sourceHash = 'a'.repeat(64)
  return {
    preview_url: 'http://runtime.local/__preview?ticket=visual',
    artifact_id: `visual-artifact-${versionNo}`,
    preview_kind: 'page',
    entry_descriptor: { entry_type: 'module', module_path: 'src/views/PG202604020001.vue' },
    viewport_width: 1600,
    viewport_height: 900,
    visual_edit: {
      protocol_version: 1,
      page_id: 31,
      base_version_no: versionNo,
      source_hash: sourceHash,
      module_path: 'src/views/PG202604020001.vue',
      component_schemas: {},
      warnings: [],
      manifest: {
        protocol_version: 1,
        module_path: 'src/views/PG202604020001.vue',
        source_hash: sourceHash,
        diagnostics: [],
        tailwind_catalog: { version: 1, groups: [] },
        root: {
          node_id: 'root',
          kind: 'root',
          tag: 'template',
          source_range: { start: 0, end: 100 },
          bindings: [],
          children: [{
            node_id: 'node-card',
            kind: 'component',
            tag: 'Card',
            source_range: { start: 10, end: 90 },
            bindings: [{
              binding_id: 'binding-title',
              node_id: 'node-card',
              kind: 'text',
              value_type: 'string',
              value: '原标题',
              source_range: { start: 20, end: 30 },
              editable: true,
              source: { kind: 'template-literal' },
            }],
            children: [],
          }],
        },
      },
    },
  }
}

describe('page screenshot views', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    localStorage.clear()
    anchorClickMock.mockImplementation(() => undefined)
    Object.defineProperty(HTMLAnchorElement.prototype, 'click', { configurable: true, value: anchorClickMock })
    routeState.params.workspaceId = '11'
    routeState.params.projectId = '21'
    routeState.params.pageId = '31'

    listProjectsMock.mockResolvedValue({
      items: [{
        id: 21,
        name: '项目 A',
        code: 'PRJ202604020001',
        status: 'active',
        description: null,
        workspace_id: 11,
        workspace_name: '工作空间 A',
        ...defaultProjectConfigs,
        created_at: '2026-04-02T10:00:00Z',
        updated_at: '2026-04-02T10:00:00Z',
        created_by: 1,
        updated_by: 1,
      }],
      total: 1,
      page: 1,
      page_size: 100,
    })
    getWorkspaceMock.mockResolvedValue({
      id: 11,
      code: 'WS202604020001',
      name: '工作空间 A',
      description: null,
      status: 'active',
      last_opened_at: null,
      default_theme_key: 'lightblue',
      created_at: '2026-04-02T10:00:00Z',
      updated_at: '2026-04-02T10:00:00Z',
      created_by: 1,
      updated_by: 1,
    })
    getProjectMock.mockResolvedValue({
      id: 21,
      workspace_id: 11,
      workspace_name: '工作空间 A',
      code: 'PRJ202604020001',
      name: '项目 A',
      description: null,
      status: 'active',
      ...defaultProjectConfigs,
      created_at: '2026-04-02T10:00:00Z',
      updated_at: '2026-04-02T10:00:00Z',
      created_by: 1,
      updated_by: 1,
    })
    listPageVersionsMock.mockResolvedValue([])
    getPageCurrentComponentIndexMock.mockResolvedValue({
      page_id: 31,
      current_version_no: 1,
      page_version_id: 101,
      components: ['Icon'],
      resources: [{ component_name: 'Icon', resource_attr: 'name', resource_name: 'home' }],
    })
    getProjectRoutesMock.mockResolvedValue({ routes: [] })
    replaceProjectRoutesMock.mockResolvedValue({ routes: [] })
    batchRefreshPageScreenshotJobsMock.mockResolvedValue({
      job_group_id: 'screenshot-group-1',
      status: 'running',
      requested_count: 1,
      pending_count: 1,
      running_count: 0,
      succeeded_count: 0,
      failed_count: 0,
      skipped_count: 0,
      page_ids: [],
      jobs: [],
      failures: [],
    })
    waitForPageScreenshotJobGroupMock.mockResolvedValue({
      job_group_id: 'screenshot-group-1',
      status: 'succeeded',
      requested_count: 1,
      pending_count: 0,
      running_count: 0,
      succeeded_count: 1,
      failed_count: 0,
      skipped_count: 0,
      page_ids: [31],
      jobs: [],
      failures: [],
    })
    listPagesMock.mockResolvedValue({
      items: [createPageListPayload()],
      total: 1,
      page: 1,
      page_size: 100,
    })
    updateProjectMock.mockResolvedValue({
      id: 21,
      workspace_id: 11,
      workspace_name: '工作空间 A',
      code: 'PRJ202604020001',
      name: '项目 A',
      description: null,
      status: 'active',
      ...defaultProjectConfigs,
      created_at: '2026-04-02T10:00:00Z',
      updated_at: '2026-04-02T10:00:00Z',
      created_by: 1,
      updated_by: 1,
    })
    copyPageToProjectMock.mockResolvedValue(createPageDetailPayload({
      id: 41,
      code: 'PG202604020041',
      title: '页面复制',
      project_id: 22,
      project_name: '项目 B',
      is_in_project_route: false,
      route_bindings: [],
    }))
    createProjectPreviewArtifactMock.mockResolvedValue({
      preview_url: 'http://runtime.local/__preview?ticket=current',
      artifact_id: 'artifact-1',
      preview_kind: 'page',
      entry_descriptor: {
        entry_type: 'module',
        module_path: 'src/views/PG202604020001.vue',
      },
      viewport_width: 1600,
      viewport_height: 900,
    })
    createPageVisualEditPreviewArtifactMock.mockResolvedValue(createVisualEditArtifact(1))
  })

  it('PagesView 收到智能体创建页面事件后应刷新列表并跳转新页面', async () => {
    listPagesMock
      .mockResolvedValueOnce({
        items: [],
        total: 0,
        page: 1,
        page_size: 100,
      })
      .mockResolvedValueOnce({
        items: [
          {
            id: 42,
            code: 'PG202604020042',
            page_content: '<template><div>created</div></template>',
            current_version_no: 1,
            file_type: 'vue',
            title: '智能体创建页面',
            summary: null,
            status: 'active',
            workspace_id: 11,
            workspace_name: '工作空间 A',
            project_id: 21,
            project_name: '项目 A',
            created_at: '2026-04-02T10:30:00Z',
            updated_at: '2026-04-02T10:30:00Z',
            created_by: 1,
            updated_by: 1,
            screenshot_url: null,
            screenshot_version_no: null,
            screenshot_is_latest: false,
            screenshot_updated_at: null,
            is_in_project_route: false,
            route_bindings: [],
          },
        ],
        total: 1,
        page: 1,
        page_size: 100,
      })

    render(PagesView, createTestingRenderOptions())

    expect(await screen.findByText('未加入路由')).toBeInTheDocument()
    window.dispatchEvent(new CustomEvent('agent:project-pages-updated', {
      detail: {
        workspaceId: 11,
        projectId: 21,
        pageId: 42,
        toolName: 'create_project_page',
        result: { success: true, page_id: 42 },
      },
    }))

    await waitFor(() => {
      expect(listPagesMock.mock.calls.length).toBeGreaterThanOrEqual(2)
      expect(pushMock).toHaveBeenCalledWith('/workspaces/11/projects/21/pages/42')
    })
  })

  it('PagesView 收到智能体项目配置事件后应刷新项目详情', async () => {
    render(PagesView, createTestingRenderOptions())

    expect(await screen.findByText('项目 A')).toBeInTheDocument()
    getProjectMock.mockResolvedValueOnce({
      id: 21,
      workspace_id: 11,
      workspace_name: '工作空间 A',
      code: 'PRJ202604020001',
      name: '智能体更新项目',
      description: '样式配置已刷新',
      status: 'active',
      ...defaultProjectConfigs,
      created_at: '2026-04-02T10:00:00Z',
      updated_at: '2026-04-02T10:30:00Z',
      created_by: 1,
      updated_by: 1,
    })

    window.dispatchEvent(new CustomEvent('agent:project-updated', {
      detail: {
        workspaceId: 11,
        projectId: 21,
        toolName: 'update_entity',
        result: { success: true, project_id: 21 },
      },
    }))

    await waitFor(() => {
      expect(getProjectMock.mock.calls.length).toBeGreaterThanOrEqual(2)
      expect(screen.getByText('智能体更新项目')).toBeInTheDocument()
    })
  })

  it('PageDetailView 收到智能体页面写回事件后应刷新详情并重建 Runtime 预览', async () => {
    getPageMock
      .mockResolvedValueOnce({
        id: 31,
        code: 'PG202604020001',
        page_content: '<template><div>old</div></template>',
        current_version_no: 1,
        file_type: 'vue',
        title: '页面详情',
        summary: '摘要',
        status: 'active',
        workspace_id: 11,
        workspace_name: '工作空间 A',
        project_id: 21,
        project_name: '项目 A',
        created_at: '2026-04-02T10:00:00Z',
        updated_at: '2026-04-02T10:00:00Z',
        created_by: 1,
        updated_by: 1,
        screenshot_url: null,
        screenshot_version_no: null,
        screenshot_is_latest: false,
        screenshot_updated_at: null,
        is_in_project_route: false,
        route_bindings: [],
      })
      .mockResolvedValueOnce({
        id: 31,
        code: 'PG202604020001',
        page_content: '<template><div>agent updated</div></template>',
        current_version_no: 2,
        file_type: 'vue',
        title: '智能体更新后',
        summary: '摘要',
        status: 'active',
        workspace_id: 11,
        workspace_name: '工作空间 A',
        project_id: 21,
        project_name: '项目 A',
        created_at: '2026-04-02T10:00:00Z',
        updated_at: '2026-04-02T10:20:00Z',
        created_by: 1,
        updated_by: 1,
        screenshot_url: null,
        screenshot_version_no: null,
        screenshot_is_latest: false,
        screenshot_updated_at: null,
        is_in_project_route: false,
        route_bindings: [],
      })

    render(PageDetailView, createTestingRenderOptions())

    expect(await screen.findByText('页面详情')).toBeInTheDocument()
    await waitFor(() => {
      expect(createProjectPreviewArtifactMock).toHaveBeenCalledWith(21, 'src/views/PG202604020001.vue')
    })
    createProjectPreviewArtifactMock.mockClear()

    window.dispatchEvent(new CustomEvent('agent:page-updated', {
      detail: {
        workspaceId: 11,
        projectId: 21,
        pageId: 31,
        toolName: 'apply_page_edits',
        result: { success: true, page_id: 31 },
      },
    }))

    await waitFor(() => {
      expect(getPageMock).toHaveBeenCalledTimes(2)
      expect(createProjectPreviewArtifactMock).toHaveBeenCalledWith(21, 'src/views/PG202604020001.vue')
      expect(screen.getByText('智能体更新后')).toBeInTheDocument()
    })
    expect(screen.getByTitle('runtime-preview')).toHaveAttribute('src', expect.stringContaining('http://runtime.local/__preview?ticket=current&t='))
  })

  it('PageDetailView 收到项目页面列表事件后应刷新当前页详情但不重建 Runtime 预览', async () => {
    getPageMock
      .mockResolvedValueOnce(createPageDetailPayload())
      .mockResolvedValueOnce(createPageDetailPayload({
        title: '路由刷新后的页面',
        is_in_project_route: true,
        route_bindings: [{ route_id: 101, parent_route: null, route: 'home', full_path: '/home' }],
      }))

    render(PageDetailView, createTestingRenderOptions())

    expect(await screen.findByText('页面详情')).toBeInTheDocument()
    await waitFor(() => {
      expect(createProjectPreviewArtifactMock).toHaveBeenCalledWith(21, 'src/views/PG202604020001.vue')
    })
    createProjectPreviewArtifactMock.mockClear()

    window.dispatchEvent(new CustomEvent('agent:project-pages-updated', {
      detail: {
        workspaceId: 11,
        projectId: 21,
        toolName: 'update_project_route_tree',
        result: { success: true },
      },
    }))

    await waitFor(() => {
      expect(getPageMock).toHaveBeenCalledTimes(2)
      expect(screen.getByText('路由刷新后的页面')).toBeInTheDocument()
    })
    expect(createProjectPreviewArtifactMock).not.toHaveBeenCalled()
  })

  it('PageDetailView 恢复页面版本后应重新生成当前 Runtime 预览', async () => {
    const currentPage = createPageDetailPayload({
      current_version_no: 2,
      metadata_revision: 7,
      page_content: '<template><div>current</div></template>',
    })
    const restoredPage = createPageDetailPayload({
      current_version_no: 3,
      page_content: '<template><div>restored</div></template>',
    })
    getPageMock.mockResolvedValue(currentPage)
    listPageVersionsMock.mockResolvedValue([
      {
        id: 102,
        page_id: 31,
        version_no: 2,
        version_label: '20260402-101000',
        file_type: 'vue',
        storage_type: 'snapshot',
        is_important: false,
        is_current: true,
        snapshot_name: null,
        change_note: null,
        content_size: currentPage.page_content.length,
        created_at: '2026-04-02T10:10:00Z',
        created_by: 1,
      },
      {
        id: 101,
        page_id: 31,
        version_no: 1,
        version_label: '20260402-100000',
        file_type: 'vue',
        storage_type: 'snapshot',
        is_important: false,
        is_current: false,
        snapshot_name: null,
        change_note: null,
        content_size: 40,
        created_at: '2026-04-02T10:00:00Z',
        created_by: 1,
      },
    ])
    restorePageVersionMock.mockResolvedValue(restoredPage)

    render(PageDetailView, createTestingRenderOptions())

    expect(await screen.findByText('页面详情')).toBeInTheDocument()
    await waitFor(() => {
      expect(createProjectPreviewArtifactMock).toHaveBeenCalledTimes(1)
    })
    createProjectPreviewArtifactMock.mockClear()

    await fireEvent.click(screen.getByRole('button', { name: '版本' }))
    await screen.findByRole('heading', { name: '版本历史' })
    await fireEvent.click(screen.getByRole('button', { name: '恢复' }))

    await waitFor(() => {
      expect(restorePageVersionMock).toHaveBeenCalledWith(31, 1, {
        base_version_no: 2,
        metadata_revision: 7,
        change_note: '恢复到 20260402-100000',
      })
      expect(createProjectPreviewArtifactMock).toHaveBeenCalledWith(21, 'src/views/PG202604020001.vue')
    })
  })

  it('PageDetailView 收到截图刷新事件后只刷新页面数据，不重建 Runtime 预览', async () => {
    getPageMock
      .mockResolvedValueOnce(createPageDetailPayload())
      .mockResolvedValueOnce(createPageDetailPayload({
        screenshot_url: '/media/page-screenshots/PG202604020001.png?v=1712049300000',
        screenshot_version_no: 1,
        screenshot_is_latest: true,
        screenshot_updated_at: '2026-04-02T10:30:00Z',
      }))

    render(PageDetailView, createTestingRenderOptions())

    expect(await screen.findByText('页面详情')).toBeInTheDocument()
    await waitFor(() => {
      expect(createProjectPreviewArtifactMock).toHaveBeenCalledWith(21, 'src/views/PG202604020001.vue')
    })
    createProjectPreviewArtifactMock.mockClear()

    window.dispatchEvent(new CustomEvent('agent:page-updated', {
      detail: {
        workspaceId: 11,
        projectId: 21,
        pageId: 31,
        toolName: 'analyze_visuals',
        result: { items: [{ source: { source_type: 'page_screenshot', page_id: 31, screenshot_refreshed: true } }] },
      },
    }))
    window.dispatchEvent(new CustomEvent('agent:project-pages-updated', {
      detail: {
        workspaceId: 11,
        projectId: 21,
        pageId: 31,
        toolName: 'analyze_visuals',
        result: { items: [{ source: { source_type: 'page_screenshot', page_id: 31, screenshot_refreshed: true } }] },
      },
    }))

    await waitFor(() => {
      expect(getPageMock).toHaveBeenCalledTimes(2)
    })
    expect(createProjectPreviewArtifactMock).not.toHaveBeenCalled()
  })

  it('PageDetailView 应只保留预览与备注主面板，并通过编辑按钮打开统一编辑弹窗', async () => {
    getPageMock.mockResolvedValue(createPageDetailPayload())

    render(PageDetailView, createTestingRenderOptions())

    expect(await screen.findByText('页面详情')).toBeInTheDocument()
    expect(screen.getByText('摘要')).toBeInTheDocument()
    expect(screen.queryByText('.vue')).toBeNull()
    expect(screen.queryByText('启用')).toBeNull()
    expect(screen.queryByText('未修改')).toBeNull()
    expect(screen.queryByText(/最近更新/)).toBeNull()

    expect(screen.getByRole('button', { name: '上一页' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: '下一页' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: '版本' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: '刷新预览' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: '截图' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: '资源' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: '编辑' })).toBeInTheDocument()
    // 未加入项目路由的页面没有放映入口，避免打开与当前页无关的整项目快照。
    expect(screen.queryByRole('button', { name: '放映' })).toBeNull()
    expect(screen.queryByRole('button', { name: '编辑器' })).toBeNull()
    expect(screen.queryByRole('button', { name: '可视化' })).toBeNull()
    expect(screen.queryByRole('button', { name: '保存' })).toBeNull()
    expect(screen.queryByRole('button', { name: '刷新' })).toBeNull()

    await fireEvent.click(screen.getByRole('button', { name: '编辑' }))

    expect(await screen.findByRole('heading', { name: '编辑页面 · 页面详情' })).toBeInTheDocument()
    expect(screen.getByTitle('页面详情 可视化编辑画布')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: '源码编辑' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: '可视化编辑' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: '关闭页面编辑' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: '编辑器' })).toBeNull()
    expect(screen.queryByRole('button', { name: '可视化' })).toBeNull()
    expect(screen.getByRole('button', { name: '保存' })).toBeDisabled()

    await fireEvent.click(screen.getByRole('button', { name: '源码编辑' }))

    expect(await screen.findByRole('button', { name: 'monaco-mark-dirty' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: '保存' })).toBeInTheDocument()
  })

  it('未加入路由的页面不渲染放映入口', async () => {
    getPageMock.mockResolvedValue(createPageDetailPayload())

    render(PageDetailView, createTestingRenderOptions())

    expect(await screen.findByText('页面详情')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: '放映' })).toBeNull()
    expect(screen.queryByText('从首页放映')).toBeNull()
    expect(screen.queryByText('从当前页放映')).toBeNull()
  })

  it('放映按钮以当前页在路由树中的第一条绑定作为入口', async () => {
    getPageMock.mockResolvedValue(createPageDetailPayload({
      is_in_project_route: true,
      route_bindings: [{ route_id: 101, parent_route: null, route: 'home', full_path: '/home' }],
    }))
    createProjectPreviewArtifactMock.mockResolvedValue({
      preview_url: 'http://backend.local/preview/artifacts/rt_current?token=t',
      artifact_id: 'rt_current',
    })
    const openMock = vi.spyOn(window, 'open').mockReturnValue({
      closed: false,
      location: { replace: vi.fn() },
    } as unknown as Window)

    try {
      render(PageDetailView, createTestingRenderOptions())

      await fireEvent.click(await screen.findByRole('button', { name: '放映' }))

      await waitFor(() => {
        expect(createProjectPreviewArtifactMock).toHaveBeenCalledWith(21, '/home')
      })
    } finally {
      openMock.mockRestore()
    }
  })

  it('PageDetailView 与编辑弹窗应限制超长页面标题并保留完整悬浮提示', async () => {
    const longTitle = '这是一个用于验证页面详情和编辑弹窗标题超长后省略显示的特别长页面名称'.repeat(3)
    getPageMock.mockResolvedValue(createPageDetailPayload({ title: longTitle }))

    render(PageDetailView, createTestingRenderOptions())

    const detailTitle = await screen.findByRole('heading', { name: longTitle })
    expect(detailTitle).toHaveClass('truncate', 'max-w-[36rem]')
    expect(detailTitle).toHaveAttribute('title', longTitle)

    await fireEvent.click(screen.getByRole('button', { name: '编辑' }))
    const dialogTitle = await screen.findByRole('heading', { name: `编辑页面 · ${longTitle}` })
    expect(dialogTitle).toHaveClass('truncate')
    expect(dialogTitle.parentElement).toHaveClass('max-w-[24rem]')
    expect(dialogTitle).toHaveAttribute('title', `编辑页面 · ${longTitle}`)
  })

  it('PageDetailView 非 Vue 页面应直接打开源码编辑且隐藏可视化入口', async () => {
    getPageMock.mockResolvedValue(createPageDetailPayload({
      file_type: 'md',
      page_content: '# 文档页面',
    }))

    render(PageDetailView, createTestingRenderOptions())

    expect(await screen.findByText('页面详情')).toBeInTheDocument()
    await fireEvent.click(screen.getByRole('button', { name: '编辑' }))

    expect(await screen.findByRole('button', { name: 'monaco-mark-dirty' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: '源码编辑' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: '可视化编辑' })).toBeNull()
    expect(createPageVisualEditPreviewArtifactMock).not.toHaveBeenCalled()
  })

  it('PageDetailView 编辑弹窗应提供版本与资源入口', async () => {
    getPageMock.mockResolvedValue(createPageDetailPayload())

    render(PageDetailView, createTestingRenderOptions())

    expect(await screen.findByText('页面详情')).toBeInTheDocument()
    await fireEvent.click(screen.getByRole('button', { name: '编辑' }))
    await screen.findByTitle('页面详情 可视化编辑画布')

    const versionButtons = screen.getAllByRole('button', { name: '版本' })
    const usageButtons = screen.getAllByRole('button', { name: '资源' })
    // 编辑弹窗使用可访问模态层后，背景中的页面工具栏会被正确地标为不可访问。
    expect(versionButtons).toHaveLength(1)
    expect(usageButtons).toHaveLength(1)

    await fireEvent.click(versionButtons[versionButtons.length - 1]!)
    expect(await screen.findByRole('heading', { name: '版本历史' })).toBeInTheDocument()
    const closeVersionButtons = screen.getAllByRole('button', { name: '关闭版本历史' })
    await fireEvent.click(closeVersionButtons[closeVersionButtons.length - 1]!)

    await fireEvent.click(usageButtons[usageButtons.length - 1]!)
    expect(await screen.findByRole('heading', { name: '组件与资源' })).toBeInTheDocument()
  })

  it('PageDetailView 源码保存失败时应保留编辑弹窗', async () => {
    getPageMock.mockResolvedValue(createPageDetailPayload())
    updatePageMock.mockRejectedValue(new Error('保存失败'))

    render(PageDetailView, createTestingRenderOptions())

    expect(await screen.findByText('页面详情')).toBeInTheDocument()
    await fireEvent.click(screen.getByRole('button', { name: '编辑' }))
    await screen.findByTitle('页面详情 可视化编辑画布')
    await fireEvent.click(screen.getByRole('button', { name: '源码编辑' }))
    await fireEvent.click(screen.getByRole('button', { name: 'monaco-mark-dirty' }))
    await fireEvent.click(screen.getByRole('button', { name: '关闭页面编辑' }))

    await waitFor(() => expect(messageErrorMock).toHaveBeenCalled())
    expect(screen.getByRole('button', { name: '关闭页面编辑' })).toBeInTheDocument()
  })

  it('PageDetailView 预览模式手动刷新应重建 artifact 并更新 iframe', async () => {
    const dateNowSpy = vi.spyOn(Date, 'now')
    getPageMock.mockResolvedValue(createPageDetailPayload())

    try {
      render(PageDetailView, createTestingRenderOptions())

      expect(await screen.findByText('页面详情')).toBeInTheDocument()
      await waitFor(() => {
        expect(screen.getByTitle('runtime-preview')).toHaveAttribute('src', expect.stringContaining('http://runtime.local/__preview?ticket=current&t='))
      })
      createProjectPreviewArtifactMock.mockClear()

      dateNowSpy.mockReturnValue(222)
      await fireEvent.click(screen.getByRole('button', { name: '刷新预览' }))

      await waitFor(() => {
        expect(createProjectPreviewArtifactMock).toHaveBeenCalledWith(21, 'src/views/PG202604020001.vue')
      })
      await waitFor(() => {
        expect(screen.getByTitle('runtime-preview')).toHaveAttribute('src', 'http://runtime.local/__preview?ticket=current&t=222')
      })
    } finally {
      dateNowSpy.mockRestore()
    }
  })

  it('PageDetailView 应在详情页编辑页面名称和描述', async () => {
    getPageMock.mockResolvedValue(createPageDetailPayload())
    updatePageMock.mockResolvedValue(createPageDetailPayload({
      title: '页面详情新标题',
      summary: '新摘要',
    }))

    render(PageDetailView, createTestingRenderOptions())

    expect(await screen.findByText('页面详情')).toBeInTheDocument()
    await fireEvent.click(screen.getByRole('button', { name: '编辑页面名称和描述' }))
    await fireEvent.update(screen.getByPlaceholderText('请输入页面名称'), '页面详情新标题')
    await fireEvent.update(screen.getByPlaceholderText('补充页面用途、关键内容或使用约束'), '新摘要')
    await fireEvent.click(screen.getByRole('button', { name: '保存' }))

    await waitFor(() => {
      expect(updatePageMock).toHaveBeenCalledWith(31, {
        title: '页面详情新标题',
        summary: '新摘要',
      })
    })
    await waitFor(() => {
      expect(messageSuccessMock).toHaveBeenCalledWith('页面信息已更新。')
      expect(screen.getByText('页面详情新标题')).toBeInTheDocument()
    })
  })

  it('PageDetailView 应在备注面板编辑并保存演讲者备注', async () => {
    getPageMock.mockResolvedValue(createPageDetailPayload({
      speaker_notes: '旧备注',
    }))
    updatePageMock.mockResolvedValue(createPageDetailPayload({
      speaker_notes: '新备注\n第二行',
      current_version_no: 2,
    }))

    render(PageDetailView, createTestingRenderOptions())

    expect(await screen.findByText('页面详情')).toBeInTheDocument()
    await fireEvent.click(screen.getByRole('button', { name: '打开备注' }))
    const textarea = screen.getByPlaceholderText(/记录演讲时只给自己看的提示/) as HTMLTextAreaElement
    expect(textarea.value).toBe('旧备注')

    await fireEvent.update(textarea, '新备注\n第二行')
    await fireEvent.click(screen.getByRole('button', { name: '保存备注' }))

    await waitFor(() => {
      expect(updatePageMock).toHaveBeenCalledWith(31, {
        speaker_notes: '新备注\n第二行',
        change_note: '更新演讲者备注',
      })
      expect(messageSuccessMock).toHaveBeenCalledWith('演讲者备注已保存。')
    })
  })

  it('PageDetailView 从源码模式关闭编辑弹窗时应先保存再刷新预览', async () => {
    getPageMock.mockResolvedValue(createPageDetailPayload())
    updatePageMock.mockResolvedValue(createPageDetailPayload({
      page_content: '<template><SalesCard /><Icon name="home" /></template><section>dirty</section>',
      current_version_no: 2,
      updated_at: '2026-04-02T10:10:00Z',
    }))

    render(PageDetailView, createTestingRenderOptions())

    expect(await screen.findByText('页面详情')).toBeInTheDocument()
    await waitFor(() => {
      expect(createProjectPreviewArtifactMock).toHaveBeenCalledWith(21, 'src/views/PG202604020001.vue')
    })
    createProjectPreviewArtifactMock.mockClear()

    await fireEvent.click(screen.getByRole('button', { name: '编辑' }))
    await screen.findByTitle('页面详情 可视化编辑画布')
    await fireEvent.click(screen.getByRole('button', { name: '源码编辑' }))
    await fireEvent.click(screen.getByRole('button', { name: 'monaco-mark-dirty' }))
    await fireEvent.click(screen.getByRole('button', { name: '关闭页面编辑' }))

    await waitFor(() => {
      expect(updatePageMock).toHaveBeenCalledWith(31, {
        base_version_no: 1,
        page_content: '<template><SalesCard /><Icon name="home" /></template><section>dirty</section>',
        file_type: 'vue',
      })
      expect(createProjectPreviewArtifactMock).toHaveBeenCalledWith(21, 'src/views/PG202604020001.vue')
    })
    expect(updatePageMock.mock.invocationCallOrder[0]).toBeLessThan(createProjectPreviewArtifactMock.mock.invocationCallOrder[0])
    await waitFor(() => expect(screen.queryByRole('button', { name: '关闭页面编辑' })).toBeNull())
    expect(await screen.findByTitle('runtime-preview')).toHaveAttribute('src', expect.stringContaining('http://runtime.local/__preview?ticket=current&t='))
  })

  it('PageDetailView 进入可视化面板前应先保存 Monaco 草稿并使用新版本分析', async () => {
    getPageMock.mockResolvedValue(createPageDetailPayload())
    updatePageMock.mockResolvedValue(createPageDetailPayload({
      page_content: '<template><SalesCard /><Icon name="home" /></template><section>dirty</section>',
      current_version_no: 2,
      updated_at: '2026-04-02T10:10:00Z',
    }))
    createPageVisualEditPreviewArtifactMock.mockResolvedValue(createVisualEditArtifact(2))

    render(PageDetailView, createTestingRenderOptions())

    expect(await screen.findByText('页面详情')).toBeInTheDocument()
    await waitFor(() => expect(createProjectPreviewArtifactMock).toHaveBeenCalled())
    await fireEvent.click(screen.getByRole('button', { name: '编辑' }))
    await screen.findByTitle('页面详情 可视化编辑画布')
    await fireEvent.click(screen.getByRole('button', { name: '源码编辑' }))
    await fireEvent.click(screen.getByRole('button', { name: 'monaco-mark-dirty' }))
    createPageVisualEditPreviewArtifactMock.mockClear()
    await fireEvent.click(screen.getByRole('button', { name: '可视化编辑' }))

    await waitFor(() => {
      expect(updatePageMock).toHaveBeenCalledWith(31, {
        base_version_no: 1,
        page_content: '<template><SalesCard /><Icon name="home" /></template><section>dirty</section>',
        file_type: 'vue',
      })
      expect(createPageVisualEditPreviewArtifactMock).toHaveBeenCalledWith(31, { base_version_no: 2 })
    })
    expect(updatePageMock.mock.invocationCallOrder[0]).toBeLessThan(
      createPageVisualEditPreviewArtifactMock.mock.invocationCallOrder[0],
    )
    expect(screen.getByTitle('页面详情 可视化编辑画布')).toBeInTheDocument()
  })

  it('PageDetailView 离开可视化面板前应确认放弃未保存结构化草稿', async () => {
    getPageMock.mockResolvedValue(createPageDetailPayload())
    render(PageDetailView, createTestingRenderOptions())

    expect(await screen.findByText('页面详情')).toBeInTheDocument()
    await waitFor(() => expect(createProjectPreviewArtifactMock).toHaveBeenCalled())
    await fireEvent.click(screen.getByRole('button', { name: '编辑' }))
    await screen.findByTitle('页面详情 可视化编辑画布')
    await fireEvent.click(screen.getByRole('button', { name: '页面结构（高级）' }))
    await fireEvent.click(screen.getByRole('button', { name: /组件：Card/ }))
    await fireEvent.update(await screen.findByRole('textbox'), '未保存标题')
    expect(screen.getByText('1 项待保存')).toBeInTheDocument()

    await fireEvent.click(screen.getByRole('button', { name: '源码编辑' }))

    await waitFor(() => {
      expect(createConfirmMock).toHaveBeenCalledWith(
        '离开会放弃当前可视化编辑草稿，且这些修改尚未写入页面源码。是否继续？',
        '放弃可视化编辑',
        { dangerous: true },
      )
    })
    expect(await screen.findByRole('button', { name: 'monaco-mark-dirty' })).toBeInTheDocument()
  })

  it('PageDetailView 收到 Agent 源码建议时不得绕过可视化脏草稿确认', async () => {
    getPageMock.mockResolvedValue(createPageDetailPayload())
    createConfirmMock.mockResolvedValueOnce(false)
    render(PageDetailView, createTestingRenderOptions())

    expect(await screen.findByText('页面详情')).toBeInTheDocument()
    await waitFor(() => expect(createProjectPreviewArtifactMock).toHaveBeenCalled())
    await fireEvent.click(screen.getByRole('button', { name: '编辑' }))
    await screen.findByTitle('页面详情 可视化编辑画布')
    await fireEvent.click(screen.getByRole('button', { name: '页面结构（高级）' }))
    await fireEvent.click(screen.getByRole('button', { name: /组件：Card/ }))
    await fireEvent.update(await screen.findByRole('textbox'), '未保存标题')
    window.dispatchEvent(new CustomEvent('agent:apply-suggested-content', {
      detail: { pageId: 31, content: '<template><div>Agent 建议</div></template>' },
    }))

    await waitFor(() => {
      expect(createConfirmMock).toHaveBeenCalledWith(
        '离开会放弃当前可视化编辑草稿，且这些修改尚未写入页面源码。是否继续？',
        '放弃可视化编辑',
        { dangerous: true },
      )
    })
    expect(screen.getByTitle('页面详情 可视化编辑画布')).toBeInTheDocument()
    expect(screen.getByText('1 项待保存')).toBeInTheDocument()
  })

  it('PageDetailView 已加入路由页面应按路由顺序翻页', async () => {
    getPageMock.mockResolvedValue(createPageDetailPayload({
      is_in_project_route: true,
      route_bindings: [{ route_id: 102, parent_route: null, route: 'middle', full_path: '/middle', parent_order: null, order: 20 }],
    }))
    listPagesMock.mockResolvedValue({
      items: [
        createPageListPayload({
          id: 30,
          code: 'PG202604020000',
          title: '前一页',
          is_in_project_route: true,
          route_bindings: [{ route_id: 101, parent_route: null, route: 'first', full_path: '/first', parent_order: null, order: 10 }],
        }),
        createPageListPayload({
          id: 31,
          code: 'PG202604020001',
          title: '当前页',
          is_in_project_route: true,
          route_bindings: [{ route_id: 102, parent_route: null, route: 'middle', full_path: '/middle', parent_order: null, order: 20 }],
        }),
        createPageListPayload({
          id: 32,
          code: 'PG202604020002',
          title: '后一页',
          is_in_project_route: true,
          route_bindings: [{ route_id: 103, parent_route: 'chapter', route: 'last', full_path: '/chapter/last', parent_order: 30, order: 10 }],
        }),
      ],
      total: 3,
      page: 1,
      page_size: 100,
    })

    render(PageDetailView, createTestingRenderOptions())

    expect(await screen.findByText('页面详情')).toBeInTheDocument()
    await waitFor(() => {
      expect(screen.getByRole('button', { name: '上一页' })).toBeEnabled()
      expect(screen.getByRole('button', { name: '下一页' })).toBeEnabled()
    })

    await fireEvent.click(screen.getByRole('button', { name: '上一页' }))
    await fireEvent.click(screen.getByRole('button', { name: '下一页' }))

    expect(pushMock).toHaveBeenCalledWith('/workspaces/11/projects/21/pages/30')
    expect(pushMock).toHaveBeenCalledWith('/workspaces/11/projects/21/pages/32')
  })

  it('PageDetailView 未加入路由页面应按 page_code 升序翻页', async () => {
    getPageMock.mockResolvedValue(createPageDetailPayload({
      code: 'page_b',
      is_in_project_route: false,
      route_bindings: [],
    }))
    listPagesMock.mockResolvedValue({
      items: [
        createPageListPayload({ id: 31, code: 'page_b', title: '当前页', is_in_project_route: false, route_bindings: [] }),
        createPageListPayload({ id: 32, code: 'page_c', title: '后一页', is_in_project_route: false, route_bindings: [] }),
        createPageListPayload({ id: 30, code: 'page_a', title: '前一页', is_in_project_route: false, route_bindings: [] }),
        createPageListPayload({
          id: 40,
          code: 'page_routed',
          title: '路由页',
          is_in_project_route: true,
          route_bindings: [{ route_id: 201, parent_route: null, route: 'routed', full_path: '/routed', parent_order: null, order: 10 }],
        }),
      ],
      total: 4,
      page: 1,
      page_size: 100,
    })
    createProjectPreviewArtifactMock.mockResolvedValue({
      preview_url: 'http://runtime.local/__preview?ticket=current',
      artifact_id: 'artifact-1',
      preview_kind: 'page',
      entry_descriptor: {
        entry_type: 'module',
        module_path: 'src/views/page_b.vue',
      },
      viewport_width: 1600,
      viewport_height: 900,
    })

    render(PageDetailView, createTestingRenderOptions())

    expect(await screen.findByText('页面详情')).toBeInTheDocument()
    await waitFor(() => {
      expect(screen.getByRole('button', { name: '上一页' })).toBeEnabled()
      expect(screen.getByRole('button', { name: '下一页' })).toBeEnabled()
    })

    await fireEvent.click(screen.getByRole('button', { name: '上一页' }))
    await fireEvent.click(screen.getByRole('button', { name: '下一页' }))

    expect(pushMock).toHaveBeenCalledWith('/workspaces/11/projects/21/pages/30')
    expect(pushMock).toHaveBeenCalledWith('/workspaces/11/projects/21/pages/32')
  })

  it('PageDetailView 收到当前页引用组件更新事件后应重建 Runtime 预览', async () => {
    getPageMock.mockResolvedValue(createPageDetailPayload())
    getPageCurrentComponentIndexMock.mockResolvedValue({
      page_id: 31,
      current_version_no: 1,
      page_version_id: 101,
      components: ['SalesCard'],
      resources: [],
    })

    render(PageDetailView, createTestingRenderOptions())

    expect(await screen.findByText('页面详情')).toBeInTheDocument()
    await waitFor(() => {
      expect(createProjectPreviewArtifactMock).toHaveBeenCalledWith(21, 'src/views/PG202604020001.vue')
    })
    await waitFor(() => {
      expect(getPageCurrentComponentIndexMock).toHaveBeenCalled()
    })
    createProjectPreviewArtifactMock.mockClear()

    window.dispatchEvent(new CustomEvent('agent:component-updated', {
      detail: {
        workspaceId: 11,
        projectId: 21,
        toolName: 'publish_component',
        result: {
          success: true,
          component: {
            id: 99,
            import_name: 'SalesCard',
          },
        },
      },
    }))

    await waitFor(() => {
      expect(createProjectPreviewArtifactMock).toHaveBeenCalledWith(21, 'src/views/PG202604020001.vue')
    })
  })

  it('PageDetailView 收到无关组件更新事件后不应重建 Runtime 预览', async () => {
    getPageMock.mockResolvedValue(createPageDetailPayload())
    getPageCurrentComponentIndexMock.mockResolvedValue({
      page_id: 31,
      current_version_no: 1,
      page_version_id: 101,
      components: ['SalesCard'],
      resources: [],
    })

    render(PageDetailView, createTestingRenderOptions())

    expect(await screen.findByText('页面详情')).toBeInTheDocument()
    await waitFor(() => {
      expect(createProjectPreviewArtifactMock).toHaveBeenCalledWith(21, 'src/views/PG202604020001.vue')
    })
    await waitFor(() => {
      expect(getPageCurrentComponentIndexMock).toHaveBeenCalled()
    })
    createProjectPreviewArtifactMock.mockClear()

    window.dispatchEvent(new CustomEvent('agent:component-updated', {
      detail: {
        workspaceId: 11,
        projectId: 21,
        toolName: 'apply_component_edits',
        result: {
          success: true,
          component: {
            id: 100,
            import_name: 'OtherCard',
          },
        },
      },
    }))
    await Promise.resolve()

    expect(createProjectPreviewArtifactMock).not.toHaveBeenCalled()
  })

  it('PageDetailView 收到当前页引用资源更新事件后应重建 Runtime 预览', async () => {
    getPageMock.mockResolvedValue(createPageDetailPayload())
    getPageCurrentComponentIndexMock.mockResolvedValue({
      page_id: 31,
      current_version_no: 1,
      page_version_id: 101,
      components: [],
      resources: [{ component_name: 'Icon', resource_attr: 'name', resource_name: 'home' }],
    })

    render(PageDetailView, createTestingRenderOptions())

    expect(await screen.findByText('页面详情')).toBeInTheDocument()
    await waitFor(() => {
      expect(createProjectPreviewArtifactMock).toHaveBeenCalledWith(21, 'src/views/PG202604020001.vue')
    })
    await waitFor(() => {
      expect(getPageCurrentComponentIndexMock).toHaveBeenCalled()
    })
    createProjectPreviewArtifactMock.mockClear()

    window.dispatchEvent(new CustomEvent('agent:asset-updated', {
      detail: {
        workspaceId: 11,
        projectId: 21,
        toolName: 'apply_resource_content_diff',
        result: {
          success: true,
          asset: {
            id: 8,
            name: 'home',
          },
        },
      },
    }))

    await waitFor(() => {
      expect(createProjectPreviewArtifactMock).toHaveBeenCalledWith(21, 'src/views/PG202604020001.vue')
    })
  })

  it('PageDetailView 重新截图时应先保存未保存修改再调用截图接口', async () => {
    getPageMock.mockResolvedValue({
      id: 31,
      code: 'PG202604020001',
      page_content: '<template><div>demo</div></template>',
      current_version_no: 1,
      file_type: 'vue',
      title: '页面详情',
      summary: '摘要',
      status: 'active',
      workspace_id: 11,
      workspace_name: '工作空间 A',
      project_id: 21,
      project_name: '项目 A',
      created_at: '2026-04-02T10:00:00Z',
      updated_at: '2026-04-02T10:00:00Z',
      created_by: 1,
      updated_by: 1,
      screenshot_url: null,
      screenshot_version_no: null,
      screenshot_is_latest: false,
      screenshot_updated_at: null,
      is_in_project_route: false,
      route_bindings: [],
    })
    updatePageMock.mockResolvedValue({
      id: 31,
      code: 'PG202604020001',
      page_content: '<template><div>demo</div></template><section>dirty</section>',
      current_version_no: 2,
      file_type: 'vue',
      title: '页面详情',
      summary: '摘要',
      status: 'active',
      workspace_id: 11,
      workspace_name: '工作空间 A',
      project_id: 21,
      project_name: '项目 A',
      created_at: '2026-04-02T10:00:00Z',
      updated_at: '2026-04-02T10:10:00Z',
      created_by: 1,
      updated_by: 1,
      screenshot_url: null,
      screenshot_version_no: null,
      screenshot_is_latest: false,
      screenshot_updated_at: null,
      is_in_project_route: false,
      route_bindings: [],
    })
    savePageScreenshotMock.mockResolvedValue({
      id: 31,
      code: 'PG202604020001',
      page_content: '<template><div>demo</div></template><section>dirty</section>',
      current_version_no: 2,
      file_type: 'vue',
      title: '页面详情',
      summary: '摘要',
      status: 'active',
      workspace_id: 11,
      workspace_name: '工作空间 A',
      project_id: 21,
      project_name: '项目 A',
      created_at: '2026-04-02T10:00:00Z',
      updated_at: '2026-04-02T10:10:00Z',
      created_by: 1,
      updated_by: 1,
      screenshot_url: '/media/page-screenshots/PG202604020001.png?v=1712049720000',
      screenshot_version_no: 2,
      screenshot_is_latest: true,
      screenshot_updated_at: '2026-04-02T10:12:00Z',
      is_in_project_route: false,
      route_bindings: [],
    })

    render(PageDetailView, createTestingRenderOptions())

    expect(await screen.findByText('页面详情')).toBeInTheDocument()
    await waitFor(() => {
      expect(createProjectPreviewArtifactMock).toHaveBeenCalled()
    })

    await fireEvent.click(screen.getByRole('button', { name: '编辑' }))
    await screen.findByTitle('页面详情 可视化编辑画布')
    await fireEvent.click(screen.getByRole('button', { name: '源码编辑' }))
    await fireEvent.click(screen.getByRole('button', { name: 'monaco-mark-dirty' }))
    await fireEvent.click(screen.getByRole('button', { name: '关闭页面编辑' }))
    await waitFor(() => {
      expect(updatePageMock).toHaveBeenCalledTimes(1)
      expect(screen.queryByRole('button', { name: '关闭页面编辑' })).toBeNull()
    })
    expect(screen.getByRole('button', { name: '截图' })).toBeInTheDocument()
    await fireEvent.click(screen.getByRole('button', { name: '截图' }))
    await fireEvent.click(screen.getByRole('button', { name: /重新截图/ }))

    await waitFor(() => {
      expect(updatePageMock).toHaveBeenCalledTimes(1)
      expect(savePageScreenshotMock).toHaveBeenCalledTimes(1)
    })
    expect(createProjectPreviewArtifactMock).toHaveBeenCalledWith(21, 'src/views/PG202604020001.vue')
    expect(updatePageMock.mock.invocationCallOrder[0]).toBeLessThan(savePageScreenshotMock.mock.invocationCallOrder[0])
    await waitFor(() => {
      expect(messageSuccessMock.mock.calls.some(call => call[0] === '页面截图已重新生成。')).toBe(true)
    })
    expect(await screen.findByAltText('页面详情 页面截图大图')).toHaveAttribute('src', '/media/page-screenshots/PG202604020001.png?v=1712049720000')

    const clickedAnchor = { value: null as HTMLAnchorElement | null }
    anchorClickMock.mockImplementation(function (this: HTMLAnchorElement) {
      clickedAnchor.value = this
    })
    await fireEvent.click(screen.getByRole('button', { name: '下载截图' }))

    await waitFor(() => {
      expect(anchorClickMock).toHaveBeenCalled()
    })
    expect(clickedAnchor.value?.pathname).toBe('/media/page-screenshots/PG202604020001.png')
    expect(clickedAnchor.value?.search).toBe('?v=1712049720000&download=1')
    expect(clickedAnchor.value?.download).toBe('页面详情-v2.png')
  })
})
