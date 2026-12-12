/**
 * 文件用途：管理 Runtime 外壳明暗外观偏好（跟随系统 / 明亮 / 暗色），与幻灯片内容主题严格隔离。
 */

import { computed, ref } from 'vue'
import { readRuntimePreference, runtimePreferenceKey, writeRuntimePreference } from '@/core/utils/runtime-preferences'

export type ShellThemePreference = 'system' | 'light' | 'dark'
export type ResolvedShellTheme = 'light' | 'dark'

const SHELL_THEME_STORAGE_NAME = 'shellTheme'
const VALID_PREFERENCES: readonly ShellThemePreference[] = ['system', 'light', 'dark']
const CYCLE_ORDER: readonly ShellThemePreference[] = ['system', 'light', 'dark']

const preference = ref<ShellThemePreference>('system')
const systemPrefersDark = ref(true)
let listenersInstalled = false
let mediaQueryList: MediaQueryList | null = null

/**
 * 规范化外部读取的偏好值，非法值统一回退到跟随系统。
 * @param raw 原始存储值
 */
function normalizeShellThemePreference(raw: string): ShellThemePreference {
  return (VALID_PREFERENCES as readonly string[]).includes(raw)
    ? raw as ShellThemePreference
    : 'system'
}

/** 读取当前操作系统暗色偏好；不支持 matchMedia 的环境默认暗色。 */
function readSystemPrefersDark(): boolean {
  if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') {
    return true
  }
  return window.matchMedia('(prefers-color-scheme: dark)').matches
}

/** 计算当前生效的实际主题。 */
const resolvedTheme = computed<ResolvedShellTheme>(() => {
  if (preference.value === 'system') {
    return systemPrefersDark.value ? 'dark' : 'light'
  }
  return preference.value
})

/** 将生效主题与偏好同步到文档根节点属性。 */
function syncDocumentShellTheme(): void {
  if (typeof document === 'undefined' || !document.documentElement) {
    return
  }
  document.documentElement.dataset.shellTheme = resolvedTheme.value
  document.documentElement.dataset.shellThemePreference = preference.value
}

/** 处理系统配色变化。 */
function handleMediaChange(event: MediaQueryListEvent): void {
  systemPrefersDark.value = event.matches
  syncDocumentShellTheme()
}

/** 处理同源跨窗口（如控制台与观众窗口）偏好同步。 */
function handleStorageSync(event: StorageEvent): void {
  if (event.key !== runtimePreferenceKey(SHELL_THEME_STORAGE_NAME)) {
    return
  }
  preference.value = normalizeShellThemePreference(event.newValue ?? 'system')
  syncDocumentShellTheme()
}

/** 从存储与系统状态初始化，并仅安装一次全局监听器。 */
function ensureInitialized(): void {
  if (listenersInstalled || typeof window === 'undefined') {
    syncDocumentShellTheme()
    return
  }

  listenersInstalled = true
  preference.value = normalizeShellThemePreference(readRuntimePreference(SHELL_THEME_STORAGE_NAME, 'system'))
  systemPrefersDark.value = readSystemPrefersDark()

  if (typeof window.matchMedia === 'function') {
    mediaQueryList = window.matchMedia('(prefers-color-scheme: dark)')
    if (typeof mediaQueryList.addEventListener === 'function') {
      mediaQueryList.addEventListener('change', handleMediaChange)
    }
  }
  window.addEventListener('storage', handleStorageSync)
  syncDocumentShellTheme()
}

/** 当前外观按钮简短标签。 */
const shellThemeLabel = computed(() => {
  switch (preference.value) {
    case 'light':
      return '外观：明亮'
    case 'dark':
      return '外观：暗色'
    default:
      return '外观：跟随系统'
  }
})

/** 当前外观按钮完整悬浮提示，包含当前生效状态与下一跳。 */
const shellThemeTitle = computed(() => {
  const effectiveLabel = resolvedTheme.value === 'dark' ? '暗色' : '明亮'
  if (preference.value === 'system') {
    return `外观：跟随系统（当前${effectiveLabel}），点击切换为明亮`
  }
  if (preference.value === 'light') {
    return '外观：明亮，点击切换为暗色'
  }
  return '外观：暗色，点击切换为跟随系统'
})

/**
 * 显式设置外壳外观偏好并持久化。
 * @param next 目标外观偏好
 */
function setShellTheme(next: ShellThemePreference): void {
  preference.value = next
  writeRuntimePreference(SHELL_THEME_STORAGE_NAME, next)
  syncDocumentShellTheme()
}

/**
 * 在跟随系统、明亮、暗色之间循环切换。
 */
function cycleShellTheme(): void {
  const index = CYCLE_ORDER.indexOf(preference.value)
  const next = CYCLE_ORDER[(index + 1) % CYCLE_ORDER.length] ?? 'system'
  setShellTheme(next)
}

/**
 * 仅供单元测试重置监听器并重新从当前环境初始化。
 */
export function resetShellThemeForTests(): void {
  if (mediaQueryList && typeof mediaQueryList.removeEventListener === 'function') {
    mediaQueryList.removeEventListener('change', handleMediaChange)
  }
  mediaQueryList = null
  if (typeof window !== 'undefined') {
    window.removeEventListener('storage', handleStorageSync)
  }
  listenersInstalled = false
  preference.value = 'system'
  systemPrefersDark.value = readSystemPrefersDark()
  if (typeof document !== 'undefined' && document.documentElement) {
    delete document.documentElement.dataset.shellTheme
    delete document.documentElement.dataset.shellThemePreference
  }
}

/**
 * 获取 Runtime Shell 外观状态与切换控制方法。
 */
export function useShellTheme() {
  ensureInitialized()
  return {
    preference,
    resolvedTheme,
    shellThemeLabel,
    shellThemeTitle,
    setShellTheme,
    cycleShellTheme,
  }
}
