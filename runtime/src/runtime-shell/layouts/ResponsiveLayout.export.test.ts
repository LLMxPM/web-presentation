// @vitest-environment jsdom
/* eslint-disable vue/one-component-per-file */

/**
 * 文件用途：验证 ResponsiveLayout 中导出弹窗的懒加载反馈、重复打开、加载期取消/全屏打断与失败重试行为。
 */

import { createApp, defineComponent, h, nextTick, type Component } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'
import { afterEach, describe, expect, it, vi } from 'vitest'

const { exportDialogFactorySpy } = vi.hoisted(() => ({
  exportDialogFactorySpy: vi.fn(),
}))

vi.mock('@/core/utils/config', async () => {
  const { computed } = await import('vue')
  return {
    appConfig: computed(() => ({
      app: {
        icon: 'slider',
        title: '导出懒加载测试',
        description: '',
        features: {
          showPdfExportButton: true,
          menuMode: 'text' as const,
        },
        page: {
          width: 1920,
          height: 1080,
          baseFontSize: '20px',
          iconDefaultStrokeWidth: 2,
        },
      },
    })),
    appPageConfig: computed(() => ({
      width: 1920,
      height: 1080,
      baseFontSize: '20px',
      iconDefaultStrokeWidth: 2,
    })),
    playbackConfig: computed(() => ({ supported: false, loop: false })),
    routeConfigs: computed(() => []),
    audioConfig: computed(() => ({ volume: { master: 1, narration: 1, effects: 1 }, cues: {} })),
  }
})

vi.mock('@/runtime-shell/layouts/ResponsiveSidebar.vue', async () => {
  const { defineComponent, h } = await import('vue')
  return { default: defineComponent({ name: 'ResponsiveSidebarStub', setup: () => () => h('aside') }) }
})
vi.mock('@/runtime-shell/layouts/SidePreviewStrip.vue', async () => {
  const { defineComponent, h } = await import('vue')
  return { default: defineComponent({ name: 'SidePreviewStripStub', setup: () => () => h('aside') }) }
})
vi.mock('@/runtime-shell/layouts/BottomPreviewStrip.vue', async () => {
  const { defineComponent, h } = await import('vue')
  return { default: defineComponent({ name: 'BottomPreviewStripStub', setup: () => () => h('div') }) }
})
vi.mock('@/runtime-shell/layouts/CardModePanel.vue', async () => {
  const { defineComponent, h } = await import('vue')
  return { default: defineComponent({ name: 'CardModePanelStub', setup: () => () => h('div') }) }
})
vi.mock('@runtime-kit/internal/components/viewport/ScaledCanvasViewport.vue', async () => {
  const { defineComponent, h } = await import('vue')
  return { default: defineComponent({ name: 'ScaledCanvasViewportStub', setup: (_, { slots }) => () => h('div', slots.default?.()) }) }
})
vi.mock('@/runtime-shell/playback/PlaybackHostBridge.vue', async () => {
  const { defineComponent, h } = await import('vue')
  return { default: defineComponent({ name: 'PlaybackHostBridgeStub', setup: () => () => h('div') }) }
})
vi.mock('@/runtime-shell/transitions/RuntimePageStage.vue', async () => {
  const { defineComponent, h } = await import('vue')
  return { default: defineComponent({ name: 'RuntimePageStageStub', setup: () => () => h('div') }) }
})
vi.mock('@/runtime-shell/feedback/ErrorBoundary.vue', async () => {
  const { defineComponent, h } = await import('vue')
  return { default: defineComponent({ name: 'ErrorBoundaryStub', setup: (_, { slots }) => () => h('div', slots.default?.()) }) }
})
vi.mock('@/core/composables/useMenu', async () => {
  const { computed } = await import('vue')
  return { useMenu: () => ({ menuConfig: computed(() => ({ items: [] })) }) }
})
vi.mock('@/core/composables/usePageNavigation', async () => {
  const { computed } = await import('vue')
  return {
    usePageNavigation: () => ({
      previousPage: computed(() => null),
      nextPage: computed(() => null),
      canGoPrevious: computed(() => false),
      canGoNext: computed(() => false),
      totalPages: computed(() => 0),
      goToPreviousPage: vi.fn(),
      goToNextPage: vi.fn(),
      goToPageNumber: vi.fn(async () => false),
      goToFirstPage: vi.fn(async () => false),
      goToLastPage: vi.fn(async () => false),
      getPageTitle: vi.fn(() => ''),
      getAllNavigableRoutes: vi.fn(() => []),
    }),
  }
})
vi.mock('@runtime-kit/public/composables/theme/useTheme.v1', async () => {
  const { computed } = await import('vue')
  return { useTheme: () => ({ themeStyles: computed(() => ({})) }) }
})

vi.mock('@/runtime-shell/export/ExportDialog.vue', async () => {
  exportDialogFactorySpy()
  const { defineComponent, h } = await import('vue')
  return {
    default: defineComponent({
      name: 'MockedLazyExportDialog',
      props: { visible: { type: Boolean, default: false } },
      emits: ['update:visible', 'export-error'],
      setup(props, { emit }) {
        return () => (props.visible
          ? h('div', { 'data-testid': 'real-export-dialog' }, [
              h('button', { 'data-testid': 'close-real-dialog', onClick: () => emit('update:visible', false) }, '关闭'),
            ])
          : null)
      },
    }),
  }
})

import ResponsiveLayout from './ResponsiveLayout.vue'

function deferred<T>() {
  let resolve!: (value: T) => void
  let reject!: (reason: unknown) => void
  const promise = new Promise<T>((res, rej) => {
    resolve = res
    reject = rej
  })
  return { promise, resolve, reject }
}

async function flushAsyncSteps(rounds = 6): Promise<void> {
  for (let index = 0; index < rounds; index += 1) {
    await Promise.resolve()
    await nextTick()
  }
}

function createFakeDialogComponent() {
  return defineComponent({
    name: 'FakeExportDialog',
    props: { visible: { type: Boolean, default: false } },
    emits: ['update:visible', 'export-error'],
    setup(props, { emit }) {
      return () => (props.visible
        ? h('div', { role: 'dialog', 'data-testid': 'fake-export-dialog' }, [
            h('button', { 'data-testid': 'fake-dialog-close', onClick: () => emit('update:visible', false) }, '关闭'),
          ])
        : null)
    },
  })
}

async function mountLayout(exportDialogLoader?: () => Promise<{ default: Component }>) {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: '/', component: { template: '<div />' } }],
  })
  await router.push('/')
  await router.isReady()

  const host = document.createElement('div')
  document.body.appendChild(host)
  const app = createApp(ResponsiveLayout, exportDialogLoader ? { exportDialogLoader } : {})
  app.use(router)
  app.mount(host)
  await nextTick()

  return { app, host, router }
}

afterEach(() => {
  vi.clearAllMocks()
  localStorage.clear()
  document.body.innerHTML = ''
  Object.defineProperty(document, 'fullscreenElement', { configurable: true, value: null })
})

describe('ResponsiveLayout 导出弹窗按需加载', () => {
  it('默认挂载时不触发 ExportDialog 模块导入，点击导出按钮后才加载并展示', async () => {
    const { app, host } = await mountLayout()

    expect(exportDialogFactorySpy).not.toHaveBeenCalled()
    expect(host.querySelector('[data-testid="real-export-dialog"]')).toBeNull()

    ;(host.querySelector('.nav-button--export') as HTMLButtonElement).click()
    await vi.waitFor(() => {
      expect(exportDialogFactorySpy).toHaveBeenCalledTimes(1)
    })
    await flushAsyncSteps()

    expect(host.querySelector('[data-testid="real-export-dialog"]')).not.toBeNull()
    app.unmount()
  })

  it('首次点击展示加载反馈，关闭后再重开直接显示且不重复加载', async () => {
    const pending = deferred<{ default: Component }>()
    const loaderSpy = vi.fn(() => pending.promise)
    const { app, host } = await mountLayout(loaderSpy)

    expect(loaderSpy).not.toHaveBeenCalled()

    const exportBtn = host.querySelector('.nav-button--export') as HTMLButtonElement
    exportBtn.click()
    await nextTick()

    expect(loaderSpy).toHaveBeenCalledTimes(1)
    expect(exportBtn.getAttribute('aria-busy')).toBe('true')
    expect(host.textContent).toContain('正在加载导出面板...')

    pending.resolve({ default: createFakeDialogComponent() })
    await flushAsyncSteps()

    expect(exportBtn.getAttribute('aria-busy')).toBe('false')
    expect(host.querySelector('[data-testid="fake-export-dialog"]')).not.toBeNull()

    ;(host.querySelector('[data-testid="fake-dialog-close"]') as HTMLButtonElement).click()
    await nextTick()
    expect(host.querySelector('[data-testid="fake-export-dialog"]')).toBeNull()

    exportBtn.click()
    await nextTick()
    expect(loaderSpy).toHaveBeenCalledTimes(1)
    expect(host.querySelector('[data-testid="fake-export-dialog"]')).not.toBeNull()

    app.unmount()
  })

  it('加载期间按 Escape 或点击取消关闭后，模块到达不得补弹', async () => {
    const pending = deferred<{ default: Component }>()
    const { app, host } = await mountLayout(() => pending.promise)

    ;(host.querySelector('.nav-button--export') as HTMLButtonElement).click()
    await nextTick()
    expect(host.textContent).toContain('正在加载导出面板...')

    document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }))
    await nextTick()
    expect(host.textContent).not.toContain('正在加载导出面板...')

    pending.resolve({ default: createFakeDialogComponent() })
    await flushAsyncSteps()

    expect(host.querySelector('[data-testid="fake-export-dialog"]')).toBeNull()
    app.unmount()
  })

  it('加载期间进入全屏并退出全屏后，不得补弹导出弹窗', async () => {
    const pending = deferred<{ default: Component }>()
    const { app, host } = await mountLayout(() => pending.promise)

    ;(host.querySelector('.nav-button--export') as HTMLButtonElement).click()
    await nextTick()

    Object.defineProperty(document, 'fullscreenElement', { configurable: true, value: document.documentElement })
    document.dispatchEvent(new Event('fullscreenchange'))
    await nextTick()

    pending.resolve({ default: createFakeDialogComponent() })
    await flushAsyncSteps()

    Object.defineProperty(document, 'fullscreenElement', { configurable: true, value: null })
    document.dispatchEvent(new Event('fullscreenchange'))
    await nextTick()

    expect(host.querySelector('[data-testid="fake-export-dialog"]')).toBeNull()
    app.unmount()
  })

  it('首次加载失败应显示错误与重试按钮，点击重试后可成功打开', async () => {
    const loaderSpy = vi.fn<() => Promise<{ default: Component }>>()
      .mockRejectedValueOnce(new Error('导出组件下载超时'))
      .mockResolvedValueOnce({ default: createFakeDialogComponent() })
    const consoleErrorSpy = vi.spyOn(console, 'error').mockImplementation(() => {})

    const { app, host } = await mountLayout(loaderSpy)

    ;(host.querySelector('.nav-button--export') as HTMLButtonElement).click()
    await flushAsyncSteps()

    expect(loaderSpy).toHaveBeenCalledTimes(1)
    expect(host.textContent).toContain('导出面板加载失败')
    expect(host.textContent).toContain('导出组件下载超时')

    const retryButton = Array.from(host.querySelectorAll('button')).find(btn => btn.textContent?.trim() === '重试') as HTMLButtonElement
    retryButton.click()
    await flushAsyncSteps()

    expect(loaderSpy).toHaveBeenCalledTimes(2)
    expect(host.querySelector('[data-testid="fake-export-dialog"]')).not.toBeNull()

    consoleErrorSpy.mockRestore()
    app.unmount()
  })
})
