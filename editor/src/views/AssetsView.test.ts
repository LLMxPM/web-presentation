/**
 * 文件功能：验证资源库页面对 SVG 图片文本资源与位图图片的编辑边界展示。
 */
import { workspaceOwnerKey } from '@/composables/useWorkspaceOwner'
import { ref as ownerFlag } from 'vue'
import { defineComponent, h } from 'vue'
import { fireEvent, render, screen, waitFor } from '@testing-library/vue'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import type { AssetReferenceSummary, AssetRenderHintBackfillJobGroup, AssetResponse } from '@/types/api'
import AssetsView from '@/views/AssetsView.vue'

const getWorkspaceMock = vi.fn()
const listWorkspaceAssetsMock = vi.fn()
const listWorkspaceAssetTagsMock = vi.fn()
const getWorkspaceAssetContentMock = vi.fn()
const previewWorkspaceAssetReferencesMock = vi.fn()
const deleteWorkspaceAssetMock = vi.fn()
const releasePreviewArtifactMock = vi.fn()
const uploadWorkspaceAssetMock = vi.fn()
const updateWorkspaceAssetMock = vi.fn()
const batchArchiveWorkspaceAssetsMock = vi.fn()
const batchDeleteWorkspaceAssetsMock = vi.fn()
const batchRestoreWorkspaceAssetsMock = vi.fn()
const createAssetRenderHintBackfillJobsMock = vi.fn()
const exportWorkspaceAssetPackageMock = vi.fn()
const importWorkspaceAssetPackageMock = vi.fn()
const waitForAssetRenderHintBackfillJobGroupMock = vi.fn()
const createConfirmMock = vi.fn()
const messageErrorMock = vi.fn()
const routerPushMock = vi.fn()
const createObjectURLMock = vi.fn()
const revokeObjectURLMock = vi.fn()
const anchorClickMock = vi.fn()

vi.mock('vue-router', () => ({
  useRoute: () => ({
    params: {
      workspaceId: '7',
    },
    query: {},
  }),
  useRouter: () => ({
    push: routerPushMock,
  }),
}))

vi.mock('@/api/catalog', () => ({
  getWorkspace: (...args: unknown[]) => getWorkspaceMock(...args),
}))

vi.mock('@/api/assets', () => ({
  archiveWorkspaceAsset: vi.fn(),
  batchArchiveWorkspaceAssets: (...args: unknown[]) => batchArchiveWorkspaceAssetsMock(...args),
  batchDeleteWorkspaceAssets: (...args: unknown[]) => batchDeleteWorkspaceAssetsMock(...args),
  batchRestoreWorkspaceAssets: (...args: unknown[]) => batchRestoreWorkspaceAssetsMock(...args),
  copyWorkspaceAsset: vi.fn(),
  createAssetRenderHintBackfillJobs: (...args: unknown[]) => createAssetRenderHintBackfillJobsMock(...args),
  createWorkspaceAssetContent: vi.fn(),
  deleteWorkspaceAsset: (...args: unknown[]) => deleteWorkspaceAssetMock(...args),
  exportWorkspaceAssetPackage: (...args: unknown[]) => exportWorkspaceAssetPackageMock(...args),
  getWorkspaceAssetContent: (...args: unknown[]) => getWorkspaceAssetContentMock(...args),
  importWorkspaceAssetPackage: (...args: unknown[]) => importWorkspaceAssetPackageMock(...args),
  listWorkspaceAssetTags: (...args: unknown[]) => listWorkspaceAssetTagsMock(...args),
  listWorkspaceAssets: (...args: unknown[]) => listWorkspaceAssetsMock(...args),
  previewWorkspaceAssetReferences: (...args: unknown[]) => previewWorkspaceAssetReferencesMock(...args),
  replaceWorkspaceAssetFile: vi.fn(),
  restoreWorkspaceAsset: vi.fn(),
  updateWorkspaceAsset: (...args: unknown[]) => updateWorkspaceAssetMock(...args),
  updateWorkspaceAssetContent: vi.fn(),
  uploadWorkspaceAsset: (...args: unknown[]) => uploadWorkspaceAssetMock(...args),
  waitForAssetRenderHintBackfillJobGroup: (...args: unknown[]) => waitForAssetRenderHintBackfillJobGroupMock(...args),
}))

vi.mock('@/api/preview', () => ({
  createAssetPreviewArtifact: vi.fn(),
  releasePreviewArtifact: (...args: unknown[]) => releasePreviewArtifactMock(...args),
}))

vi.mock('@/utils/message', () => ({
  createConfirm: (...args: unknown[]) => createConfirmMock(...args),
  Message: {
    error: (...args: unknown[]) => messageErrorMock(...args),
    info: vi.fn(),
    success: vi.fn(),
    warning: vi.fn(),
  },
}))

describe('AssetsView', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    Object.defineProperty(HTMLElement.prototype, 'hasPointerCapture', { configurable: true, value: () => false })
    Object.defineProperty(HTMLElement.prototype, 'setPointerCapture', { configurable: true, value: () => undefined })
    Object.defineProperty(HTMLElement.prototype, 'releasePointerCapture', { configurable: true, value: () => undefined })
    createObjectURLMock.mockReturnValue('blob:assets-zip')
    Object.defineProperty(window.URL, 'createObjectURL', { configurable: true, value: createObjectURLMock })
    Object.defineProperty(window.URL, 'revokeObjectURL', { configurable: true, value: revokeObjectURLMock })
    Object.defineProperty(HTMLAnchorElement.prototype, 'click', { configurable: true, value: anchorClickMock })
    createConfirmMock.mockResolvedValue(true)
    deleteWorkspaceAssetMock.mockResolvedValue(undefined)
    releasePreviewArtifactMock.mockResolvedValue({
      artifact_id: 'rt_own_preview',
      released_binding_count: 1,
      artifact_deleted: true,
    })
    getWorkspaceMock.mockResolvedValue({ id: 7, name: '默认工作空间' })
    listWorkspaceAssetTagsMock.mockResolvedValue(['封面'])
    listWorkspaceAssetsMock.mockResolvedValue({
      items: [
        createImageAsset({
          id: 1,
          name: 'hero_illustration',
          original_name: 'hero_illustration.svg',
          content_type: 'image/svg+xml',
          content_editable: true,
          file_hash: 'hash-svg-image',
        }),
        createImageAsset({
          id: 2,
          name: 'bitmap_photo',
          original_name: 'bitmap_photo.png',
          content_type: 'image/png',
          content_editable: false,
          file_hash: 'hash-png-image',
          url: 'https://backend.example.com/public/assets/7/hash-png-image',
        }),
      ],
      total: 2,
      page: 1,
      page_size: 24,
    })
    getWorkspaceAssetContentMock.mockResolvedValue({
      asset: createImageAsset({
        id: 1,
        name: 'hero_illustration',
        original_name: 'hero_illustration.svg',
        content_type: 'image/svg+xml',
        content_editable: true,
        file_hash: 'hash-svg-image',
      }),
      content: '<svg xmlns="http://www.w3.org/2000/svg"></svg>',
    })
    previewWorkspaceAssetReferencesMock.mockResolvedValue(createReferenceSummary())
    uploadWorkspaceAssetMock.mockResolvedValue(createImageAsset({
      id: 3,
      name: 'uploaded_cover',
      original_name: 'uploaded_cover.png',
      content_type: 'image/png',
      content_editable: false,
      file_hash: 'hash-uploaded-cover',
    }))
    updateWorkspaceAssetMock.mockImplementation((
      _workspaceId: number,
      _assetId: number,
      name: string,
      originalName: string,
      tags: string[],
      description: string | null,
      approxAspectRatio?: string | null,
    ) => Promise.resolve(createImageAsset({
      name,
      original_name: originalName,
      tags,
      description,
      approx_aspect_ratio: approxAspectRatio === undefined ? '16:9' : approxAspectRatio,
      aspect_ratio_source: approxAspectRatio === undefined ? 'auto' : 'manual',
    })))
    batchArchiveWorkspaceAssetsMock.mockResolvedValue({
      requested_count: 2,
      succeeded_count: 2,
      failed_count: 0,
      asset_ids: [1, 2],
      failures: [],
    })
    batchDeleteWorkspaceAssetsMock.mockResolvedValue({
      requested_count: 1,
      succeeded_count: 1,
      failed_count: 0,
      asset_ids: [1],
      failures: [],
    })
    batchRestoreWorkspaceAssetsMock.mockResolvedValue({
      requested_count: 1,
      succeeded_count: 1,
      failed_count: 0,
      asset_ids: [1],
      failures: [],
    })
    exportWorkspaceAssetPackageMock.mockResolvedValue({
      blob: new Blob(['zip']),
      filename: 'workspace-assets.zip',
    })
    createAssetRenderHintBackfillJobsMock.mockResolvedValue(createBackfillGroup({
      status: 'succeeded',
      requested_count: 0,
    }))
    waitForAssetRenderHintBackfillJobGroupMock.mockResolvedValue(createBackfillGroup({
      status: 'succeeded',
      requested_count: 0,
    }))
    importWorkspaceAssetPackageMock.mockResolvedValue({
      imported_count: 1,
      updated_count: 0,
      reused_count: 0,
      failed_count: 0,
      assets: [],
      failures: [],
    })
  })

  it('SVG 图片应展示为可编辑，位图图片仍不可编辑', async () => {
    renderAssetsView()

    await waitFor(() => {
      expect(screen.getAllByText('hero_illustration').length).toBeGreaterThan(0)
      expect(screen.getByText('bitmap_photo')).toBeInTheDocument()
    })
    await fireEvent.click(screen.getAllByText('hero_illustration')[0])
    await fireEvent.click(screen.getByText('内容编辑'))

    await waitFor(() => {
      expect(screen.getByText('写入内容会自动保留写入前副本。')).toBeInTheDocument()
    })
    expect(screen.getByDisplayValue('<svg xmlns="http://www.w3.org/2000/svg"></svg>')).toBeInTheDocument()

    await fireEvent.click(screen.getByText('关闭'))

    await fireEvent.click(screen.getByText('bitmap_photo'))
    await fireEvent.click(screen.getByText('内容编辑'))

    await waitFor(() => {
      expect(screen.getByText('该资源不支持文本内容编辑')).toBeInTheDocument()
    })
    expect(screen.getByText('位图图标和位图图片只能复制、归档、删除或维护元数据。')).toBeInTheDocument()
  })

  it('资源管理页默认展示全部非字体资源，并不提供字体类型管理入口', async () => {
    renderAssetsView()

    await waitFor(() => {
      expect(listWorkspaceAssetsMock).toHaveBeenCalledWith(7, expect.objectContaining({ excludeAssetType: 'font' }))
      expect(screen.getAllByText('hero_illustration').length).toBeGreaterThan(0)
    })
    expect(screen.getByRole('radio', { name: '全部' })).toBeChecked()
    expect(screen.getByRole('radiogroup', { name: '资源类型筛选' })).toBeInTheDocument()
    expect(screen.queryByRole('radio', { name: '字体' })).toBeNull()

    await fireEvent.click(screen.getByText('上传资源'))
    expect(screen.queryByRole('option', { name: '字体' })).toBeNull()
    await fireEvent.pointerDown(screen.getByRole('combobox'), { button: 0, pointerType: 'mouse' })
    expect(screen.getByRole('option', { name: '音频' })).toBeInTheDocument()
    await fireEvent.click(screen.getByText('取消'))

    await fireEvent.click(screen.getByText('新建内容资源'))
    expect(screen.queryByRole('option', { name: '字体' })).toBeNull()
    await fireEvent.pointerDown(screen.getByRole('combobox'), { button: 0, pointerType: 'mouse' })
    expect(screen.queryByRole('option', { name: '音频' })).toBeNull()
  })

  it('音频资源详情应提供原生试听且不开放文本编辑', async () => {
    Object.defineProperty(HTMLMediaElement.prototype, 'pause', { configurable: true, value: vi.fn() })
    listWorkspaceAssetsMock.mockResolvedValue({
      items: [createImageAsset({
        id: 21,
        name: 'page_voice',
        file_name: 'voice-hash.mp3',
        original_name: 'page_voice.mp3',
        content_type: 'audio/mpeg',
        asset_type: 'audio',
        asset_role: 'content',
        render_type: 'audio',
        content_editable: false,
        file_hash: 'voice-hash',
        url: 'https://backend.example.com/public/assets/7/voice-hash',
      })],
      total: 1,
      page: 1,
      page_size: 24,
    })

    renderAssetsView()

    await waitFor(() => {
      expect(screen.getByText('page_voice')).toBeInTheDocument()
    })
    await fireEvent.click(screen.getByText('page_voice'))

    const audio = document.querySelector('audio')
    expect(audio).toHaveAttribute('controls')
    expect(audio).not.toHaveAttribute('autoplay')
    expect(screen.queryByText('资源预览：page_voice')).toBeNull()

    await fireEvent.click(screen.getByText('内容编辑'))
    expect(screen.getByText('音频是二进制资源：请通过「替换」上传新的音频文件更新内容；页面通过资源名引用并配置旁白或交互音效。')).toBeInTheDocument()
  })

  it('应使用统一页面标题、筛选栏和工具面板承载资源列表', async () => {
    renderAssetsView()

    await waitFor(() => {
      expect(screen.getByText('hero_illustration')).toBeInTheDocument()
    })
    expect(screen.getByRole('heading', { name: '默认工作空间 · 资源库' })).toBeInTheDocument()
    expect(screen.getByRole('textbox', { name: '搜索资源' })).toBeInTheDocument()
    expect(screen.getByText('筛选资源')).toBeInTheDocument()
    expect(screen.getByText('资源预览')).toBeInTheDocument()
  })

  it('资源为空时应通过统一数据状态展示当前筛选结果', async () => {
    listWorkspaceAssetsMock.mockResolvedValue({
      items: [],
      total: 0,
      page: 1,
      page_size: 24,
    })
    renderAssetsView()

    await waitFor(() => {
      expect(screen.getByText('暂无资源')).toBeInTheDocument()
    })
    expect(screen.getByText('调整筛选条件，或上传第一项资源。')).toBeInTheDocument()
  })

  it('选择标签时应按当前状态范围筛选资源列表', async () => {
    renderAssetsView()

    await waitFor(() => {
      expect(screen.getByRole('button', { name: '封面' })).toBeInTheDocument()
    })
    await fireEvent.click(screen.getByRole('button', { name: '封面' }))

    await waitFor(() => {
      expect(listWorkspaceAssetsMock).toHaveBeenLastCalledWith(7, expect.objectContaining({
        status: 'active',
        includeHistory: false,
        historyOnly: false,
        excludeAssetType: 'font',
        tag: '封面',
      }))
    })
  })

  it('切换归档视图时应按归档范围重新读取标签', async () => {
    renderAssetsView()

    await waitFor(() => {
      expect(listWorkspaceAssetTagsMock).toHaveBeenCalledWith(7, expect.objectContaining({
        status: 'active',
        includeHistory: false,
        historyOnly: false,
      }))
    })
    await fireEvent.click(screen.getByText('已归档'))

    await waitFor(() => {
      expect(listWorkspaceAssetTagsMock).toHaveBeenCalledWith(7, expect.objectContaining({
        status: 'archived',
        includeHistory: false,
        historyOnly: false,
      }))
    })
  })

  it('新建内容资源应提供图片类型选项', async () => {
    renderAssetsView()

    await waitFor(() => {
      expect(screen.getAllByText('hero_illustration').length).toBeGreaterThan(0)
    })
    await fireEvent.click(screen.getByText('新建内容资源'))

    expect(screen.getByPlaceholderText('输入 SVG 图片 / SVG 图标 / Draw.io XML / Mermaid / Chart JSON/YAML / Formula 内容')).toHaveClass('resize-none')
    await fireEvent.pointerDown(screen.getByRole('combobox'), { button: 0, pointerType: 'mouse' })
    const imageOption = screen.getByRole('option', { name: '图片' })
    expect(imageOption).toBeInTheDocument()
  })

  it('资源管理页应能按选择类型上传资源', async () => {
    const { container } = renderAssetsView()

    await waitFor(() => {
      expect(screen.getAllByText('hero_illustration').length).toBeGreaterThan(0)
    })
    await fireEvent.click(screen.getByText('上传资源'))
    await fireEvent.pointerDown(screen.getByRole('combobox'), { button: 0, pointerType: 'mouse' })
    const imageOption = screen.getByRole('option', { name: '图片' })
    await fireEvent.pointerUp(imageOption, { button: 0, pointerType: 'mouse' })
    await fireEvent.click(imageOption)
    await fireEvent.update(screen.getByPlaceholderText('可留空'), '封面,营销')
    await fireEvent.change(
      container.querySelector('input[type="file"][multiple]')!,
      { target: { files: [new File(['fake'], 'uploaded_cover.png', { type: 'image/png' })] } },
    )

    await waitFor(() => {
      expect(uploadWorkspaceAssetMock).toHaveBeenCalledWith(
        7,
        expect.any(File),
        'image',
        ['封面', '营销'],
      )
    })
  })

  it('资源详情应支持维护近似比例', async () => {
    renderAssetsView()

    await waitFor(() => {
      expect(screen.getAllByText('hero_illustration').length).toBeGreaterThan(0)
    })
    await fireEvent.click(screen.getAllByText('hero_illustration')[0])
    await fireEvent.update(screen.getByPlaceholderText('16:9'), '4:3')
    await fireEvent.click(screen.getByText('保存信息'))

    await waitFor(() => {
      expect(updateWorkspaceAssetMock).toHaveBeenCalledWith(
        7,
        1,
        'hero_illustration',
        'hero_illustration.svg',
        [],
        null,
        '4:3',
        6,
      )
    })
  })

  it('资源多选操作应提供比例重算入口', async () => {
    const formulaAsset = createImageAsset({
      id: 10,
      name: 'formula_ratio',
      original_name: 'formula_ratio.tex',
      content_type: 'text/plain',
      asset_type: 'formula',
      render_type: 'formula',
      content_editable: true,
    })
    listWorkspaceAssetsMock.mockResolvedValue({
      items: [formulaAsset],
      total: 1,
      page: 1,
      page_size: 24,
    })

    renderAssetsView()

    await waitFor(() => {
      expect(screen.getByText('formula_ratio')).toBeInTheDocument()
    })
    // 初始无选中时不展示批量工具条，但卡片复选框已就绪（悬停即选）
    expect(screen.queryByRole('toolbar', { name: '资源批量操作' })).toBeNull()
    await fireEvent.click(screen.getByLabelText('选择资源 formula_ratio'))
    await fireEvent.click(screen.getByRole('button', { name: /重算比例/ }))

    expect(screen.getByText('重新计算选中资源比例')).toBeInTheDocument()
    expect(screen.getByText('预览结果')).toBeInTheDocument()
    expect(screen.getByText('仅处理当前已勾选的 Image、Video、Draw.io、Formula、Mermaid 资源，其他类型会自动忽略。')).toBeInTheDocument()
  })

  it('图片资源多选后应支持重新计算比例', async () => {
    const imageAsset = createImageAsset({
      id: 13,
      name: 'poster_image',
      original_name: 'poster_image.png',
      content_type: 'image/png',
      asset_type: 'image',
      render_type: 'image',
      content_editable: false,
    })
    listWorkspaceAssetsMock.mockResolvedValue({
      items: [imageAsset],
      total: 1,
      page: 1,
      page_size: 24,
    })
    createAssetRenderHintBackfillJobsMock.mockResolvedValue(createBackfillGroup({
      status: 'succeeded',
      requested_count: 1,
      succeeded_count: 1,
    }))

    renderAssetsView()

    await waitFor(() => {
      expect(screen.getByText('poster_image')).toBeInTheDocument()
    })
    await fireEvent.click(screen.getByLabelText('选择资源 poster_image'))
    await fireEvent.click(screen.getByRole('button', { name: /重算比例/ }))
    await fireEvent.click(screen.getByText('开始预览'))

    await waitFor(() => {
      expect(createAssetRenderHintBackfillJobsMock).toHaveBeenCalledWith(7, expect.objectContaining({
        asset_ids: [13],
        asset_types: ['image'],
        mode: 'preview',
      }))
    })
  })

  it('预览比例回填后应支持应用可更新项', async () => {
    const formulaAsset = createImageAsset({
      id: 11,
      name: 'formula_ratio',
      original_name: 'formula_ratio.tex',
      content_type: 'text/plain',
      asset_type: 'formula',
      render_type: 'formula',
      content_editable: true,
    })
    listWorkspaceAssetsMock.mockResolvedValue({
      items: [formulaAsset],
      total: 1,
      page: 1,
      page_size: 24,
    })
    createAssetRenderHintBackfillJobsMock
      .mockResolvedValueOnce(createBackfillGroup({
        job_group_id: 'preview-group',
        status: 'pending',
        requested_count: 1,
        pending_count: 1,
      }))
      .mockResolvedValueOnce(createBackfillGroup({
        job_group_id: 'apply-group',
        status: 'pending',
        requested_count: 1,
        pending_count: 1,
      }))
    waitForAssetRenderHintBackfillJobGroupMock
      .mockResolvedValueOnce(createBackfillGroup({
        job_group_id: 'preview-group',
        status: 'succeeded',
        requested_count: 1,
        succeeded_count: 1,
        jobs: [{
          id: 1,
          job_group_id: 'preview-group',
          workspace_id: 7,
          asset_id: 11,
          asset_name: 'formula_ratio',
          asset_type: 'formula',
          source: 'manual',
          mode: 'preview',
          overwrite_manual: false,
          status: 'succeeded',
          attempt_count: 1,
          current_render_metadata: null,
          next_render_metadata: { aspect_ratio: '2:1' },
          current_approx_aspect_ratio: null,
          next_approx_aspect_ratio: '2:1',
          error_code: null,
          error_message: null,
          created_by: 1,
          created_at: '2026-07-01T10:00:00+08:00',
          updated_at: '2026-07-01T10:00:00+08:00',
          started_at: '2026-07-01T10:00:00+08:00',
          finished_at: '2026-07-01T10:00:01+08:00',
        }],
      }))
      .mockResolvedValueOnce(createBackfillGroup({
        job_group_id: 'apply-group',
        status: 'succeeded',
        requested_count: 1,
        succeeded_count: 1,
      }))

    renderAssetsView()

    await waitFor(() => {
      expect(screen.getByText('formula_ratio')).toBeInTheDocument()
    })
    await fireEvent.click(screen.getByLabelText('选择资源 formula_ratio'))
    await fireEvent.click(screen.getByRole('button', { name: /重算比例/ }))
    await fireEvent.click(screen.getByText('开始预览'))

    await waitFor(() => {
      expect(createAssetRenderHintBackfillJobsMock).toHaveBeenCalledWith(7, expect.objectContaining({
        asset_ids: [11],
        asset_types: ['formula'],
        mode: 'preview',
      }))
    })
    await waitFor(() => {
      expect(screen.getByText('应用可更新项')).toBeInTheDocument()
    })
    await fireEvent.click(screen.getByText('应用可更新项'))

    await waitFor(() => {
      expect(createAssetRenderHintBackfillJobsMock).toHaveBeenLastCalledWith(7, expect.objectContaining({
        asset_ids: [11],
        mode: 'apply',
      }))
    })
  })

  it('Formula 资源详情应支持重新计算比例', async () => {
    const formulaAsset = createImageAsset({
      id: 12,
      name: 'detail_formula',
      original_name: 'detail_formula.tex',
      content_type: 'text/plain',
      asset_type: 'formula',
      render_type: 'formula',
      content_editable: true,
      approx_aspect_ratio: null,
      aspect_ratio_source: null,
    })
    listWorkspaceAssetsMock.mockResolvedValue({
      items: [formulaAsset],
      total: 1,
      page: 1,
      page_size: 24,
    })
    createAssetRenderHintBackfillJobsMock.mockResolvedValue(createBackfillGroup({
      status: 'succeeded',
      requested_count: 1,
      succeeded_count: 1,
    }))

    renderAssetsView()

    await waitFor(() => {
      expect(screen.getByText('detail_formula')).toBeInTheDocument()
    })
    await fireEvent.click(screen.getByText('detail_formula'))
    await fireEvent.click(screen.getByText('重新计算比例'))

    await waitFor(() => {
      expect(createAssetRenderHintBackfillJobsMock).toHaveBeenCalledWith(7, expect.objectContaining({
        asset_ids: [12],
        asset_types: ['formula'],
        mode: 'apply',
      }))
    })
  })

  it('替换资源文件时应按当前资源类型限制可选扩展名', async () => {
    const { container } = renderAssetsView()

    await waitFor(() => {
      expect(screen.getAllByText('hero_illustration').length).toBeGreaterThan(0)
    })
    await fireEvent.click(screen.getAllByText('hero_illustration')[0])

    const replaceInput = container.querySelector('input[type="file"]:not([multiple])') as HTMLInputElement
    expect(replaceInput.accept).toContain('.png')
    expect(replaceInput.accept).toContain('.svg')
    expect(replaceInput.accept).not.toContain('.ttf')
  })

  it('启用资源应支持多选后批量归档', async () => {
    renderAssetsView()

    await waitFor(() => {
      expect(screen.getAllByText('hero_illustration').length).toBeGreaterThan(0)
    })
    await fireEvent.click(screen.getByLabelText('选择资源 hero_illustration'))
    await fireEvent.click(screen.getByLabelText('选择资源 bitmap_photo'))
    await fireEvent.click(screen.getByText('归档'))

    await waitFor(() => {
      expect(createConfirmMock).toHaveBeenCalledWith(
        expect.stringContaining('确认归档选中的 2 个资源吗'),
        '批量归档资源',
        expect.objectContaining({ dangerous: true }),
      )
      expect(batchArchiveWorkspaceAssetsMock).toHaveBeenCalledWith(7, [1, 2])
    })
  })

  it('选中资源后应支持批量导出 zip', async () => {
    renderAssetsView()

    await waitFor(() => {
      expect(screen.getAllByText('hero_illustration').length).toBeGreaterThan(0)
    })
    await fireEvent.click(screen.getByLabelText('选择资源 hero_illustration'))
    await fireEvent.click(screen.getByLabelText('选择资源 bitmap_photo'))
    await fireEvent.click(screen.getByText('导出'))

    await waitFor(() => {
      expect(exportWorkspaceAssetPackageMock).toHaveBeenCalledWith(7, [1, 2])
      expect(anchorClickMock).toHaveBeenCalledTimes(1)
    })
    expect(createObjectURLMock).toHaveBeenCalledWith(expect.any(Blob))
  })

  it('应支持选择资源压缩包导入并刷新列表', async () => {
    const { container } = renderAssetsView()

    await waitFor(() => {
      expect(screen.getAllByText('hero_illustration').length).toBeGreaterThan(0)
    })
    await fireEvent.change(
      container.querySelector('input[type="file"][accept=".zip,application/zip"]')!,
      { target: { files: [new File(['zip'], 'workspace-assets.zip', { type: 'application/zip' })] } },
    )

    await waitFor(() => {
      expect(importWorkspaceAssetPackageMock).toHaveBeenCalledWith(7, expect.any(File))
      expect(listWorkspaceAssetsMock).toHaveBeenCalled()
    })
  })

  it('归档资源应支持多选后批量恢复', async () => {
    listWorkspaceAssetsMock.mockImplementation((_workspaceId: number, options: { status?: string }) => {
      if (options.status === 'archived') {
        return Promise.resolve({
          items: [
            createImageAsset({
              id: 5,
              name: 'archived_restore_cover',
              status: 'archived',
              archived_at: '2026-05-01T11:00:00+08:00',
            }),
          ],
          total: 1,
          page: 1,
          page_size: 24,
        })
      }
      return Promise.resolve({ items: [], total: 0, page: 1, page_size: 24 })
    })
    batchRestoreWorkspaceAssetsMock.mockResolvedValue({
      requested_count: 1,
      succeeded_count: 1,
      failed_count: 0,
      asset_ids: [5],
      failures: [],
    })
    renderAssetsView()

    await fireEvent.click(screen.getByText('已归档'))
    await waitFor(() => {
      expect(screen.getByText('archived_restore_cover')).toBeInTheDocument()
    })
    await fireEvent.click(screen.getByLabelText('选择资源 archived_restore_cover'))
    await fireEvent.click(screen.getByText('恢复'))

    await waitFor(() => {
      expect(batchRestoreWorkspaceAssetsMock).toHaveBeenCalledWith(7, [5])
    })
  })

  it('归档资源应支持多选后批量删除', async () => {
    listWorkspaceAssetsMock.mockImplementation((_workspaceId: number, options: { status?: string }) => {
      if (options.status === 'archived') {
        return Promise.resolve({
          items: [
            createImageAsset({
              id: 4,
              name: 'archived_cover',
              status: 'archived',
              archived_at: '2026-05-01T11:00:00+08:00',
            }),
          ],
          total: 1,
          page: 1,
          page_size: 24,
        })
      }
      return Promise.resolve({ items: [], total: 0, page: 1, page_size: 24 })
    })
    batchDeleteWorkspaceAssetsMock.mockResolvedValue({
      requested_count: 1,
      succeeded_count: 1,
      failed_count: 0,
      asset_ids: [4],
      failures: [],
    })
    renderAssetsView()

    await fireEvent.click(screen.getByText('已归档'))
    await waitFor(() => {
      expect(screen.getByText('archived_cover')).toBeInTheDocument()
    })
    await fireEvent.click(screen.getByLabelText('选择资源 archived_cover'))
    await fireEvent.click(screen.getByText('删除'))

    await waitFor(() => {
      expect(createConfirmMock).toHaveBeenCalledWith(
        expect.stringContaining('确认删除选中的 1 个资源吗'),
        '批量删除资源',
        expect.objectContaining({ dangerous: true }),
      )
      expect(batchDeleteWorkspaceAssetsMock).toHaveBeenCalledWith(7, [4])
    })
  })

  it('勾选首项后出现固定工具条，取消选择和 Esc 可退出，弹窗打开时 Esc 不误清选区', async () => {
    renderAssetsView()

    await waitFor(() => {
      expect(screen.getByText('hero_illustration')).toBeInTheDocument()
    })

    expect(screen.queryByRole('toolbar', { name: '资源批量操作' })).toBeNull()
    expect(screen.getByRole('button', { name: '全选本页' })).toBeInTheDocument()

    await fireEvent.click(screen.getByLabelText('选择资源 hero_illustration'))
    expect(screen.getByRole('toolbar', { name: '资源批量操作' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: '全选本页' })).toBeNull()
    expect(screen.queryByRole('button', { name: '退出选择' })).toBeNull()
    expect(screen.getByRole('button', { name: '全选本页 (2)' })).toBeInTheDocument()

    // 打开详情弹窗后按 Esc 不应清空已选资源
    await fireEvent.click(screen.getAllByRole('button', { name: '打开详情' })[0])
    await waitFor(() => {
      expect(screen.getByText('资源预览：hero_illustration')).toBeInTheDocument()
    })
    await fireEvent.keyDown(window, { key: 'Escape' })
    expect(screen.getByRole('toolbar', { name: '资源批量操作' })).toBeInTheDocument()

    // 确保详情弹窗关闭后再按 Esc 退出多选
    const closeDetailBtn = screen.queryByRole('button', { name: '关闭资源详情' })
    if (closeDetailBtn) {
      await fireEvent.click(closeDetailBtn)
    }
    await waitFor(() => {
      expect(screen.queryByText('资源预览：hero_illustration')).toBeNull()
    })
    await fireEvent.keyDown(window, { key: 'Escape' })
    expect(screen.queryByRole('toolbar', { name: '资源批量操作' })).toBeNull()

    // 再次勾选并点击「取消选择」退出
    await fireEvent.click(screen.getByLabelText('选择资源 bitmap_photo'))
    expect(screen.getByRole('toolbar', { name: '资源批量操作' })).toBeInTheDocument()
    await fireEvent.click(screen.getByRole('button', { name: '取消选择' }))
    expect(screen.queryByRole('toolbar', { name: '资源批量操作' })).toBeNull()
  })

  it('点击头部全选本页可一键进入多选态并切换全选', async () => {
    renderAssetsView()

    await waitFor(() => {
      expect(screen.getByText('hero_illustration')).toBeInTheDocument()
    })

    await fireEvent.click(screen.getByRole('button', { name: '全选本页' }))
    expect(screen.getByText('已选择 2 项')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: '取消本页全选' })).toBeInTheDocument()

    await fireEvent.click(screen.getByRole('button', { name: '取消本页全选' }))
    expect(screen.queryByRole('toolbar', { name: '资源批量操作' })).toBeNull()
  })

  it('多选态下支持点击卡片主体切换勾选以及 Shift 区间连选', async () => {
    listWorkspaceAssetsMock.mockResolvedValue({
      items: [
        createImageAsset({ id: 1, name: 'asset_1', original_name: 'a1.svg' }),
        createImageAsset({ id: 2, name: 'asset_2', original_name: 'a2.svg' }),
        createImageAsset({ id: 3, name: 'asset_3', original_name: 'a3.svg' }),
      ],
      total: 3,
      page: 1,
      page_size: 24,
    })

    renderAssetsView()

    await waitFor(() => {
      expect(screen.getByText('asset_1')).toBeInTheDocument()
    })

    await fireEvent.click(screen.getByLabelText('选择资源 asset_1'))
    expect(screen.getByText('已选择 1 项')).toBeInTheDocument()

    // Shift + 点击第 3 项卡片主体，应连选 1、2、3
    await fireEvent.click(screen.getByText('asset_3'), { shiftKey: true })
    expect(screen.getByText('已选择 3 项')).toBeInTheDocument()

    // 多选态下普通点击第 2 项卡片主体应取消第 2 项勾选，而非打开详情
    await fireEvent.click(screen.getByText('asset_2'))
    expect(screen.getByText('已选择 2 项')).toBeInTheDocument()
    expect(screen.queryByRole('dialog')).toBeNull()
  })

  it('纯 icon 勾选时重算比例禁用；包含可重算资源时显示计数', async () => {
    listWorkspaceAssetsMock.mockResolvedValue({
      items: [
        createImageAsset({ id: 1, name: 'pure_icon', original_name: 'pure_icon.svg', asset_type: 'icon', render_type: 'icon' }),
        createImageAsset({ id: 2, name: 'diagram_one', original_name: 'diagram.drawio', asset_type: 'drawio', render_type: 'drawio' }),
      ],
      total: 2,
      page: 1,
      page_size: 24,
    })

    renderAssetsView()

    await waitFor(() => {
      expect(screen.getByText('pure_icon')).toBeInTheDocument()
    })

    await fireEvent.click(screen.getByLabelText('选择资源 pure_icon'))
    const disabledBackfillBtn = screen.getByRole('button', { name: '重算比例' })
    expect(disabledBackfillBtn).toBeDisabled()

    await fireEvent.click(screen.getByLabelText('选择资源 diagram_one'))
    const activeBackfillBtn = screen.getByRole('button', { name: '重算比例 (1)' })
    expect(activeBackfillBtn).not.toBeDisabled()
  })

  it('批量操作部分失败时仅保留当前页失败项选择并可查看与关闭完整失败明细', async () => {
    batchArchiveWorkspaceAssetsMock.mockResolvedValue({
      requested_count: 2,
      succeeded_count: 1,
      failed_count: 1,
      asset_ids: [1, 2],
      failures: [
        { asset_id: 2, code: 'ASSET_REFERENCED', detail: '仍被首页引用，无法直接归档' },
      ],
    })
    listWorkspaceAssetsMock
      .mockResolvedValueOnce({
        items: [
          createImageAsset({ id: 1, name: 'hero_illustration' }),
          createImageAsset({ id: 2, name: 'bitmap_photo', original_name: 'bitmap_photo.png', content_type: 'image/png' }),
        ],
        total: 2,
        page: 1,
        page_size: 24,
      })
      .mockResolvedValueOnce({
        items: [
          createImageAsset({ id: 2, name: 'bitmap_photo', original_name: 'bitmap_photo.png', content_type: 'image/png' }),
        ],
        total: 1,
        page: 1,
        page_size: 24,
      })

    renderAssetsView()

    await waitFor(() => {
      expect(screen.getByText('hero_illustration')).toBeInTheDocument()
    })

    await fireEvent.click(screen.getByLabelText('选择资源 hero_illustration'))
    await fireEvent.click(screen.getByLabelText('选择资源 bitmap_photo'))
    await fireEvent.click(screen.getByRole('button', { name: '归档' }))

    await waitFor(() => {
      expect(screen.getByText(/批量归档部分失败：成功 1 项，失败 1 项/)).toBeInTheDocument()
    })
    expect(screen.getByText('bitmap_photo：')).toBeInTheDocument()
    expect(screen.getByText('仍被首页引用，无法直接归档')).toBeInTheDocument()
    expect(screen.getByText('已选择 1 项')).toBeInTheDocument()
    expect(screen.getByLabelText('选择资源 bitmap_photo')).toHaveAttribute('data-state', 'checked')

    await fireEvent.click(screen.getByRole('button', { name: '关闭失败明细' }))
    expect(screen.queryByText(/批量归档部分失败/)).toBeNull()
  })

  it('未打开详情时不显示首卡单选高亮，多选态下不渲染居中双按钮蒙层', async () => {
    const { container } = renderAssetsView()

    await waitFor(() => {
      expect(screen.getByText('hero_illustration')).toBeInTheDocument()
    })

    const firstCard = container.querySelector('article')!
    expect(firstCard.className).not.toContain('ring-1')
    expect(screen.getAllByRole('button', { name: '复制资源 name' })).toHaveLength(2)

    await fireEvent.click(screen.getByLabelText('选择资源 hero_illustration'))
    expect(screen.queryByRole('button', { name: '复制资源 name' })).toBeNull()
  })

  it('引用检查应展示项目音效、构建额外资源、在途任务占用及总数，并支持各类引用路由跳转', async () => {
    previewWorkspaceAssetReferencesMock.mockResolvedValue(createReferenceSummary({
      page_count: 1,
      component_version_count: 1,
      theme_count: 1,
      font_count: 1,
      project_audio_cue_count: 1,
      project_build_extra_asset_count: 1,
      active_binding_count: 1,
      total_count: 7,
      has_references: true,
      can_delete: false,
      blocking_reasons: [
        { code: 'ASSET_REFERENCED_BY_PROJECT_AUDIO_CUE', kind: 'project_audio_cue', count: 1, message: '被 1 个项目音效绑定引用' },
      ],
      references: [
        { kind: 'page', id: 101, name: '封面页', project_id: 11, project_name: '季度汇报', page_status: 'archived' },
        { kind: 'component_version', id: 201, component_id: 31, name: '数据卡', version_no: 2 },
        { kind: 'theme', id: 301, name: '深蓝主题' },
        { kind: 'font', id: 401, name: 'brand_font' },
        { kind: 'project_audio_cue', id: 11, project_id: 11, project_name: '季度汇报', name: '季度汇报', cue_key: 'interaction.confirm' },
        { kind: 'project_build_extra_asset', id: 12, project_id: 12, project_name: '年度总结', name: '年度总结' },
        { kind: 'active_binding', id: 501, name: 'preview_artifact:rt_abc', owner_kind: 'preview_artifact', owner_key: 'rt_abc', expires_at: '2026-12-06T12:00:00Z' },
      ],
    }))

    renderAssetsView()
    await waitFor(() => {
      expect(screen.getByText('hero_illustration')).toBeInTheDocument()
    })
    await fireEvent.click(screen.getByText('hero_illustration'))

    await waitFor(() => {
      expect(screen.getByText('7')).toBeInTheDocument()
    })
    await fireEvent.click(screen.getByText('引用检查'))

    expect(
      screen.getByText('页面 1，组件版本 1，主题 1，字体配置 1，项目音效 1，项目构建额外资源 1，在途任务占用 1。'),
    ).toBeInTheDocument()
    expect(screen.getByText('项目音效')).toBeInTheDocument()
    expect(screen.getByText('项目构建额外资源')).toBeInTheDocument()
    expect(screen.getByText('在途任务占用')).toBeInTheDocument()

    const pageRow = screen.getByText('封面页（项目：季度汇报） [已归档]')
    const componentVersionRow = screen.getByText('数据卡 v2')
    const themeRow = screen.getByText('深蓝主题')
    const fontRow = screen.getByText('brand_font')
    const cueRow = screen.getByText('季度汇报 · cue: interaction.confirm')
    const extraRow = screen.getByText('年度总结（构建额外资源）')
    const bindingRow = screen.getByText(/预览快照 rt_abc · 到期 /)
    expect(bindingRow).toBeInTheDocument()

    await fireEvent.click(pageRow)
    expect(routerPushMock).toHaveBeenLastCalledWith('/workspaces/7/projects/11/pages/101')
    await fireEvent.click(componentVersionRow)
    expect(routerPushMock).toHaveBeenLastCalledWith('/workspaces/7/components?componentId=31')
    await fireEvent.click(themeRow)
    expect(routerPushMock).toHaveBeenLastCalledWith('/workspaces/7/themes')
    await fireEvent.click(fontRow)
    expect(routerPushMock).toHaveBeenLastCalledWith('/workspaces/7/themes')
    await fireEvent.click(cueRow)
    expect(routerPushMock).toHaveBeenLastCalledWith('/workspaces/7/projects/11/pages')
    await fireEvent.click(extraRow)
    expect(routerPushMock).toHaveBeenLastCalledWith('/workspaces/7/projects/12/pages')

    const callCountBeforeBindingClick = routerPushMock.mock.calls.length
    await fireEvent.click(bindingRow)
    expect(routerPushMock).toHaveBeenCalledTimes(callCountBeforeBindingClick)
  })

  it('can_delete=false 或引用检查接口失败时应拦截删除，不弹出确认框', async () => {
    listWorkspaceAssetsMock.mockResolvedValue({
      items: [
        createImageAsset({
          id: 9,
          name: 'archived_model',
          status: 'archived',
          archived_at: '2026-05-02T10:00:00+08:00',
        }),
      ],
      total: 1,
      page: 1,
      page_size: 24,
    })
    previewWorkspaceAssetReferencesMock.mockResolvedValueOnce(createReferenceSummary({
      active_binding_count: 1,
      total_count: 1,
      has_references: true,
      can_delete: false,
      blocking_reasons: [
        { code: 'ASSET_HELD_BY_ACTIVE_BINDING', kind: 'active_binding', count: 1, message: '被 1 个在途任务或有效预览快照占用' },
      ],
      references: [
        { kind: 'active_binding', id: 1, owner_kind: 'preview_artifact', owner_key: 'rt_1', expires_at: '2026-12-06T12:00:00Z' },
      ],
    }))

    renderAssetsView()
    await fireEvent.click(screen.getByText('已归档'))
    await waitFor(() => {
      expect(screen.getByText('archived_model')).toBeInTheDocument()
    })
    await fireEvent.click(screen.getByText('archived_model'))

    // 点击删除时再次预检且 can_delete=false，直接按 blocking_reasons 拦截。
    previewWorkspaceAssetReferencesMock.mockResolvedValueOnce(createReferenceSummary({
      active_binding_count: 1,
      total_count: 1,
      has_references: true,
      can_delete: false,
      blocking_reasons: [
        { code: 'ASSET_HELD_BY_ACTIVE_BINDING', kind: 'active_binding', count: 1, message: '被 1 个在途任务或有效预览快照占用' },
      ],
    }))
    await fireEvent.click(screen.getByRole('button', { name: '删除' }))
    expect(createConfirmMock).not.toHaveBeenCalled()
    expect(messageErrorMock).toHaveBeenLastCalledWith('资源无法删除：被 1 个在途任务或有效预览快照占用')

    // 当 loadReferences() 请求失败时，应中止后续删除确认弹窗并在引用 Tab 显示失败提示。
    previewWorkspaceAssetReferencesMock.mockRejectedValueOnce(new Error('network error'))
    await fireEvent.click(screen.getByRole('button', { name: '删除' }))
    expect(createConfirmMock).not.toHaveBeenCalled()
    await fireEvent.click(screen.getByText('引用检查'))
    await waitFor(() => {
      expect(screen.getByText(/引用关系检查失败：/)).toBeInTheDocument()
    })
  })

  it('仅被当前弹窗自有预览占用时删除应先释放再删除，且引用 Tab 支持独立释放 preview_artifact', async () => {
    listWorkspaceAssetsMock.mockResolvedValue({
      items: [
        createImageAsset({
          id: 19,
          name: 'archived_self_model',
          original_name: 'archived_self_model.glb',
          asset_type: 'model3d',
          render_type: 'model3d',
          content_editable: false,
          status: 'archived',
        }),
      ],
      total: 1,
      page: 1,
      page_size: 24,
    })
    previewWorkspaceAssetReferencesMock
      .mockResolvedValueOnce(createReferenceSummary({
        active_binding_count: 2,
        total_count: 2,
        has_references: true,
        can_delete: false,
        blocking_reasons: [
          {
            code: 'ASSET_HELD_BY_ACTIVE_BINDING',
            kind: 'active_binding',
            count: 2,
            message: '被 2 个在途任务或有效预览快照占用',
          },
        ],
        references: [
          {
            kind: 'active_binding',
            id: 101,
            name: 'preview_artifact:rt_own_preview',
            owner_kind: 'preview_artifact',
            owner_key: 'rt_own_preview',
            expires_at: '2026-12-06T12:00:00Z',
          },
          {
            kind: 'active_binding',
            id: 102,
            name: 'release:rel_1',
            owner_kind: 'release',
            owner_key: 'rel_1',
            expires_at: '2026-12-06T12:00:00Z',
          },
        ],
      }))
      .mockResolvedValueOnce(createReferenceSummary({
        active_binding_count: 1,
        total_count: 1,
        has_references: true,
        can_delete: false,
        blocking_reasons: [
          {
            code: 'ASSET_HELD_BY_ACTIVE_BINDING',
            kind: 'active_binding',
            count: 1,
            message: '被 1 个在途任务或有效预览快照占用',
          },
        ],
        references: [
          {
            kind: 'active_binding',
            id: 102,
            name: 'release:rel_1',
            owner_kind: 'release',
            owner_key: 'rel_1',
            expires_at: '2026-12-06T12:00:00Z',
          },
        ],
      }))
      .mockResolvedValueOnce(createReferenceSummary({
        active_binding_count: 1,
        total_count: 1,
        has_references: true,
        can_delete: false,
        blocking_reasons: [
          {
            code: 'ASSET_HELD_BY_ACTIVE_BINDING',
            kind: 'active_binding',
            count: 1,
            message: '被 1 个在途任务或有效预览快照占用',
          },
        ],
        references: [
          {
            kind: 'active_binding',
            id: 101,
            name: 'preview_artifact:rt_own_preview',
            owner_kind: 'preview_artifact',
            owner_key: 'rt_own_preview',
            expires_at: '2026-12-06T12:00:00Z',
          },
        ],
      }))

    renderAssetsView()
    await waitFor(() => {
      expect(screen.getByText('archived_self_model')).toBeInTheDocument()
    })

    await fireEvent.click(screen.getByText('archived_self_model'))
    await fireEvent.click(screen.getByText('引用检查'))

    // 当前弹窗预览带有专属标注且只有 preview_artifact 显示「释放」按钮，release 不显示「释放」。
    await waitFor(() => {
      expect(screen.getByText(/预览快照 rt_own_preview.*（当前弹窗预览）/)).toBeInTheDocument()
      expect(screen.getAllByRole('button', { name: '释放' })).toHaveLength(1)
    })

    // 独立点击「释放」后，调用 releasePreviewArtifact 并刷新引用列表。
    await fireEvent.click(screen.getByRole('button', { name: '释放' }))
    await waitFor(() => {
      expect(releasePreviewArtifactMock).toHaveBeenCalledWith('rt_own_preview')
      expect(previewWorkspaceAssetReferencesMock).toHaveBeenCalledTimes(2)
    })

    // 恢复为「仅被当前弹窗自有预览占用」后再点删除：应释放自有预览并成功删除资源。
    await fireEvent.click(screen.getByRole('button', { name: '重新生成预览' }))
    releasePreviewArtifactMock.mockClear()
    await fireEvent.click(screen.getByRole('button', { name: '删除' }))

    await waitFor(() => {
      expect(releasePreviewArtifactMock).toHaveBeenCalledWith('rt_own_preview')
      expect(deleteWorkspaceAssetMock).toHaveBeenCalledWith(7, 19)
    })
  })
})

function renderAssetsView() {
  const queryClient = new QueryClient({
    defaultOptions: {
      queries: { retry: false },
      mutations: { retry: false },
    },
  })

  return render(AssetsView, {
    global: {
      provide: { [workspaceOwnerKey]: ownerFlag(true) },
      plugins: [
        [VueQueryPlugin, { queryClient }] as [typeof VueQueryPlugin, { queryClient: QueryClient }],
      ],
      stubs: {
        AssetPreviewFrame: defineComponent({
          name: 'AssetPreviewFrame',
          props: {
            asset: {
              type: Object,
              default: null,
            },
            paused: {
              type: Boolean,
              default: false,
            },
          },
          emits: ['artifact-change', 'resume'],
          setup(props, { emit }) {
            if (props.asset && !props.paused) {
              emit('artifact-change', 'rt_own_preview')
            }
            return () => h('section', [
              h('span', `资源预览：${(props.asset as AssetResponse | null)?.name || ''}`),
              props.paused
                ? h('button', {
                  type: 'button',
                  onClick: () => {
                    emit('resume')
                    emit('artifact-change', 'rt_own_preview')
                  },
                }, '重新生成预览')
                : null,
            ])
          },
        }),
        UiButton: defineComponent({
          name: 'UiButton',
          props: {
            disabled: Boolean,
          },
          setup(props, { attrs, slots }) {
            return () => h('button', { ...attrs, disabled: props.disabled }, slots.default?.())
          },
        }),
        PageTitleBar: defineComponent({
          name: 'PageTitleBar',
          props: {
            title: {
              type: String,
              required: true,
            },
          },
          setup(props, { slots }) {
            return () => h('header', [h('h1', props.title), slots.actions?.()])
          },
        }),
      },
    },
  })
}

function createImageAsset(overrides: Partial<AssetResponse>): AssetResponse {
  return {
    id: 1,
    workspace_id: 7,
    name: 'hero_illustration',
    file_name: 'hash.svg',
    original_name: 'hero_illustration.svg',
    description: null,
    file_size: 128,
    revision: 6,
    file_hash: 'hash-svg-image',
    content_type: 'image/svg+xml',
    asset_type: 'image',
    asset_role: 'content',
    render_type: 'image',
    tags: [],
    analysis_metadata: null,
    render_metadata: null,
    status: 'active',
    archived_at: null,
    archive_reason: null,
    source_asset_id: null,
    history_kind: null,
    content_editable: true,
    url: 'https://backend.example.com/public/assets/7/hash-svg-image',
    font_config: null,
    rename_block_reason: null,
    delete_block_reason: null,
    archive_block_reason: null,
    archive_warning_reasons: [],
    created_at: '2026-05-01T10:00:00+08:00',
    updated_at: '2026-05-01T10:00:00+08:00',
    ...overrides,
  }
}

function createBackfillGroup(overrides: Partial<AssetRenderHintBackfillJobGroup>): AssetRenderHintBackfillJobGroup {
  return {
    job_group_id: 'group-1',
    status: 'succeeded',
    requested_count: 0,
    pending_count: 0,
    running_count: 0,
    succeeded_count: 0,
    failed_count: 0,
    skipped_count: 0,
    asset_ids: [],
    jobs: [],
    failures: [],
    ...overrides,
  }
}

function createReferenceSummary(overrides: Partial<AssetReferenceSummary> = {}): AssetReferenceSummary {
  return {
    theme_count: 0,
    font_count: 0,
    page_count: 0,
    component_count: 0,
    component_version_count: 0,
    project_audio_cue_count: 0,
    project_build_extra_asset_count: 0,
    active_binding_count: 0,
    blocking_reasons: [],
    references: [],
    total_count: 0,
    has_references: false,
    can_delete: true,
    ...overrides,
  }
}
