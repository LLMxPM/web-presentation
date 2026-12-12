// @vitest-environment jsdom
/**
 * 文件用途：验证外壳明暗外观偏好（跟随系统、明亮、暗色循环切换、持久化与跨窗口同步）。
 */

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { runtimePreferenceKey } from '@/core/utils/runtime-preferences'
import { resetShellThemeForTests, useShellTheme } from './useShellTheme'

interface MockMatchMedia {
  matches: boolean
  triggerChange: (nextDark: boolean) => void
}

/** 安装可控的 matchMedia 替身。 */
function installMockMatchMedia(initialDark: boolean): MockMatchMedia {
  const listeners = new Set<(event: MediaQueryListEvent) => void>()
  const mql = {
    matches: initialDark,
    media: '(prefers-color-scheme: dark)',
    onchange: null,
    addEventListener: (_type: string, cb: (event: MediaQueryListEvent) => void) => listeners.add(cb),
    removeEventListener: (_type: string, cb: (event: MediaQueryListEvent) => void) => listeners.delete(cb),
    addListener: () => {},
    removeListener: () => {},
    dispatchEvent: () => true,
  }
  Object.defineProperty(window, 'matchMedia', {
    configurable: true,
    value: vi.fn().mockReturnValue(mql),
  })
  return {
    get matches() { return mql.matches },
    triggerChange(nextDark: boolean) {
      mql.matches = nextDark
      const event = { matches: nextDark, media: mql.media } as MediaQueryListEvent
      listeners.forEach(cb => cb(event))
    },
  }
}

beforeEach(() => {
  localStorage.clear()
  resetShellThemeForTests()
})

afterEach(() => {
  resetShellThemeForTests()
  localStorage.clear()
  Reflect.deleteProperty(window, 'matchMedia')
})

describe('useShellTheme', () => {
  it('默认跟随系统配色并响应系统配色变化', () => {
    const media = installMockMatchMedia(false)
    const { preference, resolvedTheme } = useShellTheme()

    expect(preference.value).toBe('system')
    expect(resolvedTheme.value).toBe('light')
    expect(document.documentElement.dataset.shellTheme).toBe('light')
    expect(document.documentElement.dataset.shellThemePreference).toBe('system')

    media.triggerChange(true)
    expect(resolvedTheme.value).toBe('dark')
    expect(document.documentElement.dataset.shellTheme).toBe('dark')
  })

  it('支持 system -> light -> dark -> system 循环切换并持久化偏好', () => {
    installMockMatchMedia(true)
    const { preference, resolvedTheme, cycleShellTheme } = useShellTheme()

    expect(preference.value).toBe('system')
    expect(resolvedTheme.value).toBe('dark')

    cycleShellTheme()
    expect(preference.value).toBe('light')
    expect(resolvedTheme.value).toBe('light')
    expect(document.documentElement.dataset.shellTheme).toBe('light')
    expect(localStorage.getItem(runtimePreferenceKey('shellTheme'))).toBe('light')

    cycleShellTheme()
    expect(preference.value).toBe('dark')
    expect(resolvedTheme.value).toBe('dark')
    expect(document.documentElement.dataset.shellTheme).toBe('dark')

    cycleShellTheme()
    expect(preference.value).toBe('system')
    expect(resolvedTheme.value).toBe('dark')
    expect(localStorage.getItem(runtimePreferenceKey('shellTheme'))).toBe('system')
  })

  it('同源其他窗口更新偏好时应通过 storage 事件同步', () => {
    installMockMatchMedia(true)
    const { preference, resolvedTheme } = useShellTheme()
    expect(resolvedTheme.value).toBe('dark')

    window.dispatchEvent(new StorageEvent('storage', {
      key: runtimePreferenceKey('shellTheme'),
      newValue: 'light',
    }))

    expect(preference.value).toBe('light')
    expect(resolvedTheme.value).toBe('light')
    expect(document.documentElement.dataset.shellTheme).toBe('light')
  })
})
