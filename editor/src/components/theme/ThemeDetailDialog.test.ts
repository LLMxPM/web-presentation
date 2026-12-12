/**
 * 文件功能：验证主题详情弹窗会加载详情、展示关键配置，并只暴露保留的详情操作。
 */
import { workspaceOwnerKey } from '@/composables/useWorkspaceOwner'
import { ref as ownerFlag } from 'vue'
import { defineComponent, h } from 'vue'
import { fireEvent, render, screen, waitFor } from '@testing-library/vue'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import ThemeDetailDialog from './ThemeDetailDialog.vue'

const getWorkspaceThemeMock = vi.fn()
const listWorkspaceFontFamiliesMock = vi.fn()

vi.mock('@/api/assets', () => ({
  listWorkspaceFontFamilies: (...args: unknown[]) => listWorkspaceFontFamiliesMock(...args),
}))

vi.mock('@/api/themes', () => ({
  getWorkspaceTheme: (...args: unknown[]) => getWorkspaceThemeMock(...args),
}))

describe('ThemeDetailDialog', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    getWorkspaceThemeMock.mockResolvedValue(createThemeItem())
    listWorkspaceFontFamiliesMock.mockResolvedValue({
      items: [createFontFamilyItem()],
      total: 1,
      page: 1,
      page_size: 100,
    })
  })

  it('应加载并展示快速预览、颜色 token、字体绑定和品牌资源', async () => {
    renderDialog()

    await waitFor(() => {
      expect(getWorkspaceThemeMock).toHaveBeenCalledWith(7, 1)
      expect(listWorkspaceFontFamiliesMock).toHaveBeenCalledWith(7, { page: 1, page_size: 100 })
      expect(screen.getAllByText('默认主题卡').length).toBeGreaterThan(0)
    })

    expect(screen.getByText('快速预览')).toBeInTheDocument()
    expect(screen.getByText('颜色 token')).toBeInTheDocument()
    expect(screen.getByText('品牌资源')).toBeInTheDocument()
    expect(screen.getAllByText('标题字体').length).toBeGreaterThan(0)
    expect(screen.getAllByText('思源黑体').length).toBeGreaterThan(0)
    expect(screen.queryByText('Runtime YAML')).not.toBeInTheDocument()
    expect(screen.queryByText('配置摘要')).not.toBeInTheDocument()
  })

  it('应只暴露设为默认操作，并移除编辑复制删除入口', async () => {
    const { emitted } = renderDialog({ defaultThemeKey: 'other' })

    await waitFor(() => {
      expect(screen.getAllByText('默认主题卡').length).toBeGreaterThan(0)
    })

    await fireEvent.click(screen.getByRole('button', { name: /设为默认/ }))

    const events = emitted() as Record<string, unknown[][]>
    const setDefaultPayload = events.setDefault[0][0] as { id: number; key: string }

    expect(setDefaultPayload).toMatchObject({ id: 1, key: 'default' })
    expect(screen.queryByRole('button', { name: /编辑/ })).toBeNull()
    expect(screen.queryByRole('button', { name: /复制/ })).toBeNull()
    expect(screen.queryByRole('button', { name: /删除主题/ })).toBeNull()
  })
})

function renderDialog(options: { defaultThemeKey?: string } = {}) {
  return render(ThemeDetailDialog, {
    props: {
      modelValue: true,
      workspaceId: 7,
      themeId: 1,
      defaultThemeKey: options.defaultThemeKey ?? 'default',
    },
    global: {
      provide: { [workspaceOwnerKey]: ownerFlag(true) },
      stubs: {
        UiButton: defineComponent({
          name: 'UiButton',
          props: {
            disabled: Boolean,
          },
          setup(props, { attrs, slots }) {
            return () => h('button', { ...attrs, disabled: props.disabled }, slots.default?.())
          },
        }),
        UiDialog: defineComponent({
          name: 'UiDialog',
          props: {
            open: Boolean,
          },
          setup(props, { slots }) {
            return () => props.open ? h('section', slots.default?.()) : null
          },
        }),
        ThemePreviewCard: defineComponent({
          name: 'ThemePreviewCard',
          props: {
            name: {
              type: String,
              required: true,
            },
          },
          setup(props) {
            return () => h('section', { 'data-testid': 'theme-preview-card' }, props.name)
          },
        }),
      },
    },
  })
}

function createThemeItem() {
  const font = createFontItem()
  return {
    id: 1,
    workspace_id: 7,
    key: 'default',
    name: '默认主题卡',
    description: '主题描述',
    logo_asset_id: null,
    invert_logo_asset_id: null,
    project_icon_asset_id: null,
    heading_font_family_id: 20,
    body_font_family_id: 20,
    code_font_family_id: 20,
    heading_font_label: font.font_family,
    body_font_label: font.font_family,
    code_font_label: font.font_family,
    palette: createThemePalette(),
    logo_asset: null,
    invert_logo_asset: null,
    project_icon_asset: null,
    project_icon_name: 'slider',
    heading_font_family: { id: 20, name: font.font_family },
    body_font_family: { id: 20, name: font.font_family },
    code_font_family: { id: 20, name: font.font_family },
    resolved_theme_config_yaml: 'themes:\n  default:\n    colors: {}',
    created_by: null,
    updated_by: null,
    created_at: '2026-05-01T10:00:00+08:00',
    updated_at: '2026-05-01T10:00:00+08:00',
  }
}

function createFontItem() {
  return {
    id: 2,
    family_id: 20,
    workspace_id: 7,
    asset_id: 3,
    asset_name: 'SourceHanSans',
    font_family: '思源黑体',
    font_format: 'woff2',
    font_weight: '400',
    font_style: 'normal',
    font_display: 'swap',
    status: 'active' as const,
    asset_url: 'https://backend.example.com/public/assets/7/font-hash',
    created_at: '2026-05-01T10:00:00+08:00',
    updated_at: '2026-05-01T10:00:00+08:00',
  }
}

function createFontFamilyItem() {
  return {
    id: 20,
    workspace_id: 7,
    name: '思源黑体',
    faces: [createFontItem()],
    created_at: '2026-05-01T10:00:00+08:00',
    updated_at: '2026-05-01T10:00:00+08:00',
  }
}

function createThemePalette() {
  return {
    text: { primary: '#0f172a', secondary: '#475569', invert: '#ffffff' },
    background: { default: '#ffffff', invert: '#0f172a' },
    border: { default: '#cbd5e1', subtle: '#e2e8f0' },
    link: { default: '#2563eb', hover: '#1d4ed8', visited: '#7c3aed' },
    accent: ['#2563eb', '#059669', '#d97706', '#dc2626', '#7c3aed', '#0891b2'],
  }
}
