// @vitest-environment jsdom
/* eslint-disable vue/one-component-per-file */
/**
 * 文件用途：验证全屏放映控制坞的细进度条、2.5s 自动淡出、指针唤醒、静置隐匿光标及快捷键入口。
 */

import { createApp, nextTick } from 'vue'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { resetShellThemeForTests } from '@/core/composables/useShellTheme'
import PlaybackHostBridge from './PlaybackHostBridge.vue'
import type { DeckSnapshot } from './deck-types'

const playbackState = vi.hoisted(() => ({
  snapshot: null as DeckSnapshot | null,
}))

vi.mock('vue-router', () => ({
  useRouter: () => ({
    currentRoute: { value: { path: '/', query: {} } },
  }),
}))

vi.mock('@/core/router/runtime-session', () => ({
  getRuntimeSession: () => ({
    stopPlayback: null,
  }),
}))

vi.mock('./usePlaybackHost', async () => {
  const { ref: vueRef } = await import('vue')
  return {
    usePlaybackHost: () => ({
      snapshot: vueRef(playbackState.snapshot),
      errorMessage: vueRef(''),
      wakeLockState: vueRef('active'),
      muted: vueRef(false),
      canGoPrevious: vueRef(false),
      canGoNext: vueRef(true),
      start: vi.fn(),
      stop: vi.fn(),
      retry: vi.fn(),
      goPrevious: vi.fn(),
      goNext: vi.fn(),
      toggleHold: vi.fn(),
      toggleMute: vi.fn(),
      refresh: vi.fn(),
    }),
  }
})

beforeEach(() => {
  vi.useFakeTimers()
  playbackState.snapshot = {
    state: 'playing',
    path: '/page-2',
    index: 1,
    total: 4,
    loop: false,
    advanceMode: 'timer',
    held: false,
    suspended: false,
    waitingForScene: false,
    remainingMs: 3000,
    scene: null,
    issue: null,
  }
})

afterEach(() => {
  vi.clearAllTimers()
  vi.useRealTimers()
  resetShellThemeForTests()
  localStorage.clear()
  document.documentElement.style.cursor = ''
  document.body.innerHTML = ''
})

describe('PlaybackHostBridge', () => {
  it('应展示底部细进度条并按页码比例推进', async () => {
    const host = document.createElement('div')
    document.body.appendChild(host)
    const app = createApp(PlaybackHostBridge, { presenterAvailable: true })
    app.mount(host)
    await nextTick()

    const fill = host.querySelector<HTMLElement>('[data-testid="playback-progress-bar"] > div')
    expect(fill).not.toBeNull()
    expect(fill?.style.width).toBe('50%')

    app.unmount()
  })

  it('入场 2.5s 后自动淡出控制条，指针移到底部呼出，静置 3s 隐藏光标并在卸载时恢复', async () => {
    const host = document.createElement('div')
    document.body.appendChild(host)
    const app = createApp(PlaybackHostBridge)
    app.mount(host)
    await nextTick()

    const controls = host.querySelector<HTMLElement>('.runtime-playback-controls')
    expect(controls?.classList.contains('runtime-playback-controls--hidden')).toBe(false)

    vi.advanceTimersByTime(2500)
    await nextTick()
    expect(controls?.classList.contains('runtime-playback-controls--hidden')).toBe(true)

    vi.advanceTimersByTime(600)
    expect(document.documentElement.style.cursor).toBe('none')

    const pointerEvent = new Event('pointermove', { bubbles: true }) as PointerEvent
    Object.defineProperty(pointerEvent, 'clientY', { value: window.innerHeight - 20 })
    window.dispatchEvent(pointerEvent)
    await nextTick()

    expect(controls?.classList.contains('runtime-playback-controls--hidden')).toBe(false)
    expect(document.documentElement.style.cursor).toBe('')

    const awayEvent = new Event('pointermove', { bubbles: true }) as PointerEvent
    Object.defineProperty(awayEvent, 'clientY', { value: 20 })
    window.dispatchEvent(awayEvent)
    vi.advanceTimersByTime(3000)
    expect(document.documentElement.style.cursor).toBe('none')

    app.unmount()
    expect(document.documentElement.style.cursor).toBe('')
  })

  it('点击快捷键按钮应派发 shortcuts 事件', async () => {
    const onShortcuts = vi.fn()
    const host = document.createElement('div')
    document.body.appendChild(host)
    const app = createApp(PlaybackHostBridge, { onShortcuts })
    app.mount(host)
    await nextTick()

    const btn = host.querySelector<HTMLButtonElement>('[data-testid="playback-shortcuts-button"]')
    expect(btn).not.toBeNull()
    btn?.click()
    await nextTick()

    expect(onShortcuts).toHaveBeenCalledTimes(1)
    app.unmount()
  })

  it('全屏控制坞支持同步切换明亮与暗色外壳外观', async () => {
    const host = document.createElement('div')
    document.body.appendChild(host)
    const app = createApp(PlaybackHostBridge)
    app.mount(host)
    await nextTick()

    const themeBtn = host.querySelector<HTMLButtonElement>('[data-testid="playback-theme-toggle"]')
    expect(themeBtn).not.toBeNull()

    themeBtn?.click()
    await nextTick()
    expect(document.documentElement.dataset.shellTheme).toBe('light')

    themeBtn?.click()
    await nextTick()
    expect(document.documentElement.dataset.shellTheme).toBe('dark')

    app.unmount()
  })
})
