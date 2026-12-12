/**
 * 文件功能：验证项目模板导出弹窗的截图模式切换、预检刷新与下载请求参数。
 */
import { fireEvent, render, screen, waitFor } from '@testing-library/vue'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { nextTick } from 'vue'

const validateMock = vi.fn()
const exportMock = vi.fn()
const downloadBlobMock = vi.fn()

vi.mock('@/api/templates', () => ({
  validateProjectTemplatePackageExport: (...args: unknown[]) => validateMock(...args),
  exportProjectTemplatePackage: (...args: unknown[]) => exportMock(...args),
}))

vi.mock('@/utils/message', () => ({
  Message: {
    error: vi.fn(),
    success: vi.fn(),
  },
}))

vi.mock('@/utils/zip-download', () => ({
  downloadBlob: (...args: unknown[]) => downloadBlobMock(...args),
}))

import type { ProjectItem, ProjectTemplateExportValidationResult } from '@/types/api'
import ProjectTemplateExportDialog from './ProjectTemplateExportDialog.vue'

const project = {
  id: 42,
  workspace_id: 3,
  workspace_name: '测试空间',
  code: 'PRJ_EXPORT_01',
  name: '模板导出测试项目',
  description: '用于测试导出截图模式',
  is_system_managed: false,
  status: 'active',
  archived_at: null,
  page_width: 1920,
  page_height: 1080,
  base_font_size: '20px',
  icon_default_stroke_width: 2,
  show_pdf_export_button: true,
  menu_mode: 'preview',
  theme_key: null,
  style_spec_markdown: '',
  routed_page_count: 2,
  total_page_count: 2,
  first_page_title: '封面',
  first_page_screenshot_url: null,
  created_at: '2026-10-17T00:00:00Z',
  updated_at: '2026-10-17T00:00:00Z',
  created_by: 1,
  updated_by: 1,
} as unknown as ProjectItem

/** 按截图模式构造预检响应，便于区分乱序返回的结果。 */
function createValidationResult(mode: 'none' | 'cover' | 'all'): ProjectTemplateExportValidationResult {
  const cover = mode === 'none'
    ? null
    : {
        path: 'screenshots/cover.png',
        width: 1920,
        height: 1080,
        source_page_code: 'PG01',
        title: '封面',
        order: 1,
      }
  const pages = mode === 'all'
    ? [
        {
          path: 'screenshots/pages/PG01.png',
          width: 1920,
          height: 1080,
          source_page_code: 'PG01',
          title: '封面',
          order: 1,
        },
        {
          path: 'screenshots/pages/PG02.png',
          width: 1920,
          height: 1080,
          source_page_code: 'PG02',
          title: '正文',
          order: 2,
        },
      ]
    : []

  return {
    can_export: true,
    project: {
      source_project_code: 'PRJ_EXPORT_01',
      name: '模板导出测试项目',
      description: '用于测试导出截图模式',
      page_width: 1920,
      page_height: 1080,
      base_font_size: '20px',
      icon_default_stroke_width: 2,
      show_pdf_export_button: true,
      menu_mode: 'preview',
      theme_key: null,
      style_spec_markdown: '',
    },
    pages: [
      { source_page_code: 'PG01', title: '封面', summary: null, file_type: 'vue', action: 'create' },
      { source_page_code: 'PG02', title: '正文', summary: null, file_type: 'vue', action: 'create' },
    ],
    components: [],
    automatic_assets: [],
    manual_assets: [],
    themes: [],
    fonts: [],
    screenshots: { cover, pages },
    warnings: [],
    errors: [],
    missing_static_asset_names: [],
    missing_manual_asset_names: [],
    dynamic_resource_modules: [],
  }
}

const dialogStubs = {
  UiDialog: {
    props: ['open'],
    emits: ['update:open'],
    template: '<div v-if="open"><slot /><slot name="footer" /></div>',
  },
}

describe('ProjectTemplateExportDialog', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    validateMock.mockImplementation(async (_projectId: number, payload: { screenshot_mode?: 'none' | 'cover' | 'all' }) => (
      createValidationResult(payload.screenshot_mode ?? 'none')
    ))
    exportMock.mockResolvedValue({
      blob: new Blob(['zip']),
      filename: '模板导出测试项目.wptemplate.zip',
    })
  })

  it('默认应以 screenshot_mode=none 与 refresh_screenshots=false 预检并导出', async () => {
    render(ProjectTemplateExportDialog, {
      props: { open: true, project },
      global: { stubs: dialogStubs },
    })

    await waitFor(() => {
      expect(validateMock).toHaveBeenCalledWith(42, expect.objectContaining({
        screenshot_mode: 'none',
        refresh_screenshots: false,
      }))
    })

    expect(await screen.findByText('当前不导出截图，导出更快、包体积更小。')).toBeInTheDocument()
    expect(screen.queryByText('导出前刷新最新截图（关闭则直接使用已有截图或占位图）')).toBeNull()

    await fireEvent.click(screen.getByRole('button', { name: '下载项目' }))

    await waitFor(() => {
      expect(exportMock).toHaveBeenCalledWith(42, expect.objectContaining({
        screenshot_mode: 'none',
        refresh_screenshots: false,
      }))
      expect(downloadBlobMock).toHaveBeenCalled()
    })
  })

  it('首次预检尚未返回时切换模式，最新预检完成即可下载且旧结果不会覆盖摘要', async () => {
    let finishInitial!: (result: ProjectTemplateExportValidationResult) => void
    validateMock.mockImplementationOnce(() => new Promise(resolve => { finishInitial = resolve }))
    const { emitted } = render(ProjectTemplateExportDialog, {
      props: { open: true, project },
      global: { stubs: dialogStubs },
    })

    await fireEvent.click(screen.getByRole('radio', { name: '仅封面' }))
    await screen.findByText('仅导出封面图，不含其余页面截图。')
    const download = screen.getByRole('button', { name: '下载项目' })
    expect(download).toBeEnabled()
    expect(emitted('validation-change')).toEqual([[42], [null]])

    finishInitial(createValidationResult('none'))
    await fireEvent.click(download)
    expect(exportMock).toHaveBeenCalledWith(42, expect.objectContaining({ screenshot_mode: 'cover' }))
    expect(screen.getByText(/封面：screenshots\/cover.png/)).toBeInTheDocument()
  })

  it('预检期间关闭应立即解除外层入口的加载状态，迟到结果不能影响再次打开', async () => {
    let finishInitial!: (result: ProjectTemplateExportValidationResult) => void
    validateMock.mockImplementationOnce(() => new Promise(resolve => { finishInitial = resolve }))
    const { rerender, emitted } = render(ProjectTemplateExportDialog, {
      props: { open: true, project },
      global: { stubs: dialogStubs },
    })

    await rerender({ open: false, project })
    expect(emitted('validation-change')).toEqual([[42], [null]])
    await rerender({ open: true, project })
    await screen.findByText('当前不导出截图，导出更快、包体积更小。')
    const stale = createValidationResult('all')
    stale.project.name = '已关闭弹窗的旧预检'
    finishInitial(stale)
    await Promise.resolve()
    await nextTick()
    expect(screen.queryByText(stale.project.name)).toBeNull()
    expect(emitted('validation-change')).toEqual([[42], [null], [42], [null]])
    expect(screen.getByRole('button', { name: '下载项目' })).toBeEnabled()
  })

  it('模式切换预检失败时沿用上一次预检通过的模式', async () => {
    render(ProjectTemplateExportDialog, {
      props: { open: true, project },
      global: { stubs: dialogStubs },
    })
    await screen.findByText('当前不导出截图，导出更快、包体积更小。')
    validateMock.mockRejectedValueOnce(new Error('预检失败'))
    await fireEvent.click(screen.getByRole('radio', { name: '仅封面' }))
    await screen.findByText('当前不导出截图，导出更快、包体积更小。')
    await fireEvent.click(screen.getByRole('button', { name: '下载项目' }))
    expect(exportMock).toHaveBeenCalledWith(42, expect.objectContaining({ screenshot_mode: 'none' }))
  })

  it('切换到仅封面模式后应重新预检并在下载时携带 cover 与刷新开关', async () => {
    render(ProjectTemplateExportDialog, {
      props: { open: true, project },
      global: { stubs: dialogStubs },
    })

    expect(await screen.findByText('当前不导出截图，导出更快、包体积更小。')).toBeInTheDocument()

    await fireEvent.click(screen.getByRole('radio', { name: '仅封面' }))

    await waitFor(() => {
      expect(validateMock).toHaveBeenLastCalledWith(42, expect.objectContaining({
        screenshot_mode: 'cover',
        refresh_screenshots: true,
      }))
    })

    expect(await screen.findByText('仅导出封面图，不含其余页面截图。')).toBeInTheDocument()
    expect(screen.getByText('导出前刷新最新截图（关闭则直接使用已有截图或占位图）')).toBeInTheDocument()

    await fireEvent.click(screen.getByRole('button', { name: '下载项目' }))

    await waitFor(() => {
      expect(exportMock).toHaveBeenCalledWith(42, expect.objectContaining({
        screenshot_mode: 'cover',
        refresh_screenshots: true,
      }))
    })
  })

  it('切换到全部页面并取消刷新勾选后，下载应携带 screenshot_mode=all 与 refresh_screenshots=false', async () => {
    render(ProjectTemplateExportDialog, {
      props: { open: true, project },
      global: { stubs: dialogStubs },
    })

    expect(await screen.findByText('当前不导出截图，导出更快、包体积更小。')).toBeInTheDocument()

    await fireEvent.click(screen.getByRole('radio', { name: '全部页面' }))

    await waitFor(() => {
      expect(validateMock).toHaveBeenLastCalledWith(42, expect.objectContaining({
        screenshot_mode: 'all',
        refresh_screenshots: true,
      }))
    })

    expect(await screen.findByText('正文 · 1920×1080')).toBeInTheDocument()

    const checkbox = screen.getByRole('checkbox')
    await fireEvent.click(checkbox)
    await fireEvent.click(screen.getByRole('button', { name: '下载项目' }))

    await waitFor(() => {
      expect(exportMock).toHaveBeenCalledWith(42, expect.objectContaining({
        screenshot_mode: 'all',
        refresh_screenshots: false,
      }))
    })
  })
})
