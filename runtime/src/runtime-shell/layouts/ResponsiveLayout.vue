<!--
  文件用途：运行时主布局，负责暗色电影院舞台、缩放画布、侧边/底部导航协调、轻浮动控制坞、全屏放映与按需导出弹窗。
-->

<template>
  <div
    class="responsive-layout"
    v-bind="executionAttrs"
    :class="{
      'responsive-layout--fullscreen': isFullscreen,
      'responsive-layout--mobile': isMobileViewport,
    }"
    :style="layoutStyles"
  >
    <PlaybackHostBridge
      v-if="isFullscreen"
      :presenter-available="shouldShowPresenterButton"
      @presenter="openPresenterMode"
      @exit="exitSlideshow"
      @shortcuts="toggleShortcutsModal"
    />

    <!-- 响应式侧边栏 -->
    <div
      v-if="isSidebarMenuVisible"
      class="sidebar-wrapper"
      :class="{ 'sidebar-wrapper--mobile-open': isMobileViewport && !isCollapsed }"
    >
      <div
        v-if="isMobileViewport && !isCollapsed"
        class="sidebar-mobile-backdrop"
        aria-hidden="true"
        @click="handleCollapseChange(true)"
      ></div>
      <ResponsiveSidebar
        v-if="effectiveMenuMode === 'text'"
        :navigation-items="processedNavigationItems"
        :app-config="sidebarAppConfig"
        :card-mode-available="shouldShowCardModeButton"
        @collapse-change="handleCollapseChange"
        @open-card-mode="openCardMode"
      />
      <SidePreviewStrip
        v-else-if="effectiveMenuMode === 'preview'"
        :navigation-items="processedNavigationItems"
        :app-config="sidebarAppConfig"
        :mode-toggle-available="canTogglePreviewMenuMode"
        :card-mode-available="shouldShowCardModeButton"
        @collapse-change="handleCollapseChange"
        @toggle-menu-mode="toggleMenuMode"
        @open-card-mode="openCardMode"
      />
    </div>

    <!-- 主内容舞台区域 -->
    <main
      class="main-content"
      :class="{
        'main-content--collapsed': isCollapsed,
        'main-content--fullscreen': isFullscreen,
        'main-content--bottom-preview': isBottomPreviewMode,
      }"
      :style="mainContentStyles"
    >
      <transition name="page-boundary-hint">
        <div v-if="pageBoundaryMessage" class="page-boundary-hint" role="status" aria-live="polite">
          {{ pageBoundaryMessage }}
        </div>
      </transition>

      <!-- 页面内容 -->
      <div class="page-content-wrapper">
        <ScaledCanvasViewport
          :is-fullscreen="isFullscreen"
          :scale="scaleRatio"
          :design-width="pageViewport.width"
          :design-height="pageViewport.height"
        >
          <ErrorBoundary>
            <RuntimePageStage :disabled="isCardModeVisible" @started="handleTransitionStarted" />
          </ErrorBoundary>
        </ScaledCanvasViewport>
      </div>
    </main>

    <!-- 底部轻浮动控制坞（非全屏预览态） -->
    <FloatingPreviewControls
      v-if="!isFullscreen"
      :current-page="currentPageNumber"
      :total-pages="totalPages"
      :can-go-previous="canGoPrevious"
      :can-go-next="canGoNext"
      :previous-title="getPageTitle(previousPage)"
      :next-title="getPageTitle(nextPage)"
      :card-mode-available="shouldShowCardModeButton"
      :presenter-available="shouldShowPresenterButton"
      :export-available="shouldShowPdfExportButton"
      :export-loading="exportDialogLoadState === 'loading'"
      :bottom-offset-px="floatingControlsBottomOffset"
      :horizontal-offset-px="floatingControlsHorizontalOffset"
      @previous="handlePreviousPageAction"
      @next="handleNextPageAction"
      @open-card-mode="openCardMode"
      @open-presenter="openPresenterMode"
      @open-export="showExportDialog"
      @toggle-shortcuts="toggleShortcutsModal"
      @enter-slideshow="enterSlideshow"
    />

    <!-- 底部缩略图导航条 -->
    <div
      v-if="isBottomPreviewMode && !isFullscreen"
      class="bottom-preview-wrapper"
      :class="{ 'bottom-preview-wrapper--collapsed': isBottomStripCollapsed }"
    >
      <BottomPreviewStrip
        :collapsed="isBottomStripCollapsed"
        :navigation-items="processedNavigationItems"
        :page-config="pageViewport"
        :app-config="layoutAppConfig"
        :mode-toggle-available="canTogglePreviewMenuMode"
        :card-mode-available="shouldShowCardModeButton"
        @collapsed-change="handleBottomStripCollapsedChange"
        @toggle-menu-mode="toggleMenuMode"
        @open-card-mode="openCardMode"
      />
    </div>

    <!-- 导出对话框（首次点击导出时按需加载） -->
    <component
      :is="exportDialogComponent"
      v-if="!isFullscreen && exportDialogComponent && hasMountedExportDialog"
      v-model:visible="isExportDialogVisible"
      @export-error="handleExportError"
    />
    <ExportDialogLoadingModal
      v-else-if="!isFullscreen && isExportDialogVisible && !exportDialogComponent"
      :load-state="exportDialogLoadState"
      :load-error="exportDialogLoadError"
      @close="closeExportDialogFallback"
      @retry="retryLoadExportDialog"
    />

    <!-- 快捷键速查弹层 -->
    <KeyboardShortcutsModal
      :visible="isShortcutsModalVisible && !isCardModeVisible"
      @close="isShortcutsModalVisible = false"
    />

    <!-- 卡片总览灯箱 -->
    <transition name="card-mode-fade">
      <CardModePanel
        v-if="isCardModeVisible && !isFullscreen"
        :pages="cardModePages"
        :current-path="router.currentRoute.value.path"
        @close="isCardModeVisible = false"
        @select="selectCardPage"
      />
    </transition>
  </div>
</template>

<script setup lang="ts">
import { ref, shallowRef, computed, onMounted, onUnmounted, watch, type Component } from 'vue'
import { useRouter } from 'vue-router'
import { getRuntimeSession, switchRuntimeMode } from '@/core/router/runtime-session'
import { executionAttributes, provideRuntimeExecutionScope } from '@/core/execution/execution-scope'
import { readRuntimePreference, writeRuntimePreference } from '@/core/utils/runtime-preferences'
import ResponsiveSidebar from '@/runtime-shell/layouts/ResponsiveSidebar.vue'
import SidePreviewStrip from '@/runtime-shell/layouts/SidePreviewStrip.vue'
import BottomPreviewStrip from '@/runtime-shell/layouts/BottomPreviewStrip.vue'
import CardModePanel from '@/runtime-shell/layouts/CardModePanel.vue'
import FloatingPreviewControls from '@/runtime-shell/layouts/FloatingPreviewControls.vue'
import KeyboardShortcutsModal from '@/runtime-shell/layouts/KeyboardShortcutsModal.vue'
import ExportDialogLoadingModal from '@/runtime-shell/export/ExportDialogLoadingModal.vue'
import ScaledCanvasViewport from '@runtime-kit/internal/components/viewport/ScaledCanvasViewport.vue'
import PlaybackHostBridge from '@/runtime-shell/playback/PlaybackHostBridge.vue'
import RuntimePageStage from '@/runtime-shell/transitions/RuntimePageStage.vue'
import { useAudioCues } from '@/runtime-shell/audio/useAudioCues'
import ErrorBoundary from '@/runtime-shell/feedback/ErrorBoundary.vue'
import { useMenu } from '@/core/composables/useMenu'
import { usePageNavigation } from '@/core/composables/usePageNavigation'
import { appConfig as runtimeAppConfig, appPageConfig, routeConfigs, type RuntimeMenuMode } from '@/core/utils/config'
import { useTheme } from '@runtime-kit/public/composables/theme/useTheme.v1'
import {
  createPresenterChannelId,
  normalizePresenterRoutePath,
} from '@/runtime-shell/presenter/presenter-url'
import { buildPresenterPages } from '@/runtime-shell/presenter/usePresenterController'
import { openPresenterDisplayWindow } from '@/runtime-shell/presenter/presenter-window'
import {
  isEditableKeyboardTarget,
  resolveKeyboardCommand,
  type KeyboardContext,
} from '@/runtime-shell/keyboard/keyboard-map'
import type { TransitionStartedEvent } from '@/core/types/page-transition'

const props = defineProps<{
  /** 仅用于测试注入受控的导出弹窗按需加载器；生产环境走默认动态 import。 */
  exportDialogLoader?: () => Promise<{ default: Component }>
}>()

const router = useRouter()
const session = getRuntimeSession(router)
const isCollapsed = session.collapsed
// 只有根元素全屏才是放映；视频等页面内元素全屏不改变放映壳。
const isFullscreen = ref(document.fullscreenElement === document.documentElement)
const isExportDialogVisible = ref(false)
const isShortcutsModalVisible = ref(false)
const exportDialogComponent = shallowRef<Component | null>(null)
const hasMountedExportDialog = ref(false)
const exportDialogLoadState = ref<'idle' | 'loading' | 'ready' | 'error'>('idle')
const exportDialogLoadError = ref('')
let exportDialogLoadPromise: Promise<void> | null = null

const isCardModeVisible = computed({
  get: () => session.mode.value === 'cards',
  set: (value) => { void switchRuntimeMode(router, value ? 'cards' : 'normal') },
})

// 只有全屏放映使用动画初态；窗口与卡片模式保留可读海报并禁止自动推进。
const execution = provideRuntimeExecutionScope(computed(() =>
  isFullscreen.value && !isCardModeVisible.value ? 'presentation' : 'interactive-preview'))
const executionAttrs = computed(() => executionAttributes(execution.value))
const { playTransitionCue } = useAudioCues(isFullscreen)

/** 真实页面过渡开始后播放方向 cue；静音、无绑定或窗口化时稳定 no-op。 */
function handleTransitionStarted(event: TransitionStartedEvent): void {
  playTransitionCue(event.direction)
}

const pageBoundaryMessage = ref('')
let pageBoundaryMessageTimer: number | undefined

/** 当前键盘上下文：全屏即放映，卡片遮罩优先于预览。 */
const keyboardContext = computed<KeyboardContext>(() => {
  if (isFullscreen.value) {
    return 'slideshow'
  }
  return isCardModeVisible.value ? 'cards' : 'preview'
})

/** 数字跳页缓冲：总页数超过 9 时等待后续数字，否则立即跳转。 */
let gotoPageBuffer = ''
let gotoPageTimer: number | undefined
const GOTO_PAGE_BUFFER_DURATION = 600

/** 布局与缩放常量 */
const SIDEBAR_EXPANDED_WIDTH = 260
const SIDEBAR_COLLAPSED_WIDTH = 64
const MOBILE_BREAKPOINT_PX = 768
const PADDING_SIZE = 56
const FLOATING_HUD_RESERVED_HEIGHT = 52
const BOTTOM_PREVIEW_RAIL_HEIGHT = 156
const BOTTOM_PREVIEW_COLLAPSED_HEIGHT = 32
const BOTTOM_PREVIEW_BOTTOM_OFFSET = 12
const BOTTOM_PREVIEW_PAGE_GAP = 8
const PAGE_BOUNDARY_TOAST_DURATION = 1600

const { menuConfig } = useMenu()

const pageNavigation = usePageNavigation()
const {
  previousPage,
  nextPage,
  canGoPrevious,
  canGoNext,
  totalPages,
  goToPreviousPage,
  goToNextPage,
  goToPageNumber,
  goToFirstPage,
  goToLastPage,
  getPageTitle,
  getAllNavigableRoutes,
} = pageNavigation

const { themeStyles } = useTheme()

const layoutAppConfig = computed(() => runtimeAppConfig.value.app)

/** 当前配置声明的菜单模式，未知值回退到 text。 */
const configuredMenuMode = computed<RuntimeMenuMode>(() => {
  const menuMode = layoutAppConfig.value.features?.menuMode
  if (menuMode === 'preview' || menuMode === 'bottom-preview' || menuMode === 'text') {
    return menuMode
  }
  return 'text'
})

const savedMenuMode = readRuntimePreference('menuMode', configuredMenuMode.value)
const currentMenuMode = ref<RuntimeMenuMode>(['text', 'preview', 'bottom-preview'].includes(savedMenuMode) ? savedMenuMode as RuntimeMenuMode : configuredMenuMode.value)
watch(currentMenuMode, value => writeRuntimePreference('menuMode', value))
const isBottomStripCollapsed = session.bottomCollapsed

const effectiveMenuMode = computed<RuntimeMenuMode>(() => currentMenuMode.value)
const canTogglePreviewMenuMode = computed(() => configuredMenuMode.value === 'preview' || configuredMenuMode.value === 'bottom-preview')
const isBottomPreviewMode = computed(() => effectiveMenuMode.value === 'bottom-preview')
const isSidebarMenuVisible = computed(() => !isFullscreen.value && effectiveMenuMode.value !== 'bottom-preview')

const effectiveBottomPreviewRailHeight = computed(() =>
  isBottomStripCollapsed.value ? BOTTOM_PREVIEW_COLLAPSED_HEIGHT : BOTTOM_PREVIEW_RAIL_HEIGHT)

const sidebarMenuMode = computed<'text' | 'preview'>(() =>
  effectiveMenuMode.value === 'preview' ? 'preview' : 'text')

const sidebarAppConfig = computed(() => ({
  ...layoutAppConfig.value,
  features: {
    ...(layoutAppConfig.value.features || {}),
    menuMode: sidebarMenuMode.value,
  },
}))

const screenWidth = ref(window.innerWidth)
const screenHeight = ref(window.innerHeight)
const isMobileViewport = computed(() => screenWidth.value < MOBILE_BREAKPOINT_PX)

/** 底部轻浮动控制坞距离视口底部的偏移量，在底栏存在时自动停靠于底栏上方。 */
const floatingControlsBottomOffset = computed(() => {
  if (!isBottomPreviewMode.value) {
    return 14
  }
  return effectiveBottomPreviewRailHeight.value + BOTTOM_PREVIEW_BOTTOM_OFFSET + 10
})

/** 底部轻浮动控制坞水平偏移量，桌面端存在侧栏时对齐主舞台中心。 */
const floatingControlsHorizontalOffset = computed(() => {
  if (isFullscreen.value || !isSidebarMenuVisible.value || isMobileViewport.value) {
    return 0
  }
  const sidebarWidth = isCollapsed.value ? SIDEBAR_COLLAPSED_WIDTH : SIDEBAR_EXPANDED_WIDTH
  return sidebarWidth / 2
})

/** 布局层 CSS 变量，统一同步主题样式与缩略图占位尺寸。 */
const layoutStyles = computed(() => ({
  ...themeStyles.value,
  '--bottom-preview-rail-height': `${effectiveBottomPreviewRailHeight.value}px`,
  '--bottom-preview-shell-height': `${effectiveBottomPreviewRailHeight.value}px`,
  '--bottom-preview-reserved-gap': `${BOTTOM_PREVIEW_BOTTOM_OFFSET + BOTTOM_PREVIEW_PAGE_GAP}px`,
}))

/** 主内容区样式。 */
const mainContentStyles = computed(() => {
  if (!isBottomPreviewMode.value || isFullscreen.value) {
    return undefined
  }
  const reservedHeight = effectiveBottomPreviewRailHeight.value + BOTTOM_PREVIEW_BOTTOM_OFFSET + BOTTOM_PREVIEW_PAGE_GAP
  return {
    height: `calc(100vh - ${reservedHeight}px)`,
  }
})

const shouldShowPdfExportButton = computed(() => layoutAppConfig.value.features?.showPdfExportButton ?? true)
const shouldShowPresenterButton = computed(() => getAllNavigableRoutes().length > 0)
const shouldShowCardModeButton = computed(() => buildPresenterPages(routeConfigs.value).length > 0)
const cardModePages = computed(() => buildPresenterPages(routeConfigs.value))
const pageViewport = computed(() => appPageConfig.value)

/** 当前页码（兼容测试桩缺失 getCurrentPageNumber 的情况）。 */
const currentPageNumber = computed(() => {
  const fromHook = typeof pageNavigation.getCurrentPageNumber === 'function'
    ? pageNavigation.getCurrentPageNumber()
    : undefined
  if (typeof fromHook === 'number' && fromHook > 0) {
    return fromHook
  }
  const activePath = session.requestedPath.value || router.currentRoute.value.path
  const matched = getAllNavigableRoutes().find(item => item.path === activePath)
  return matched?.pageNumber ?? (totalPages.value > 0 ? 1 : 0)
})

const processedNavigationItems = computed(() => {
  try {
    return menuConfig?.value?.items || []
  } catch (error) {
    console.warn('获取导航项时出错:', error)
    return []
  }
})

const handleResize = (): void => {
  screenWidth.value = window.innerWidth
  screenHeight.value = window.innerHeight
}

const handleCollapseChange = (collapsed: boolean): void => {
  isCollapsed.value = collapsed
}

const toggleMenuMode = (): void => {
  if (!canTogglePreviewMenuMode.value) {
    return
  }
  currentMenuMode.value = currentMenuMode.value === 'bottom-preview' ? 'preview' : 'bottom-preview'
}

const handleBottomStripCollapsedChange = (collapsed: boolean): void => {
  isBottomStripCollapsed.value = collapsed
}

const toggleShortcutsModal = (): void => {
  isShortcutsModalVisible.value = !isShortcutsModalVisible.value
}

const showPageBoundaryMessage = (message: string): void => {
  if (pageBoundaryMessageTimer !== undefined) {
    window.clearTimeout(pageBoundaryMessageTimer)
  }
  pageBoundaryMessage.value = message
  pageBoundaryMessageTimer = window.setTimeout(() => {
    pageBoundaryMessage.value = ''
    pageBoundaryMessageTimer = undefined
  }, PAGE_BOUNDARY_TOAST_DURATION)
}

const handlePreviousPageAction = async (): Promise<void> => {
  if (!canGoPrevious.value) {
    showPageBoundaryMessage('当前已经是首页')
    return
  }
  await goToPreviousPage()
}

const handleNextPageAction = async (): Promise<void> => {
  if (!canGoNext.value) {
    showPageBoundaryMessage('当前已经是末页')
    return
  }
  await goToNextPage()
}

const enterSlideshow = async (): Promise<void> => {
  if (document.fullscreenElement === document.documentElement) return
  try {
    await document.documentElement.requestFullscreen()
    isFullscreen.value = document.fullscreenElement === document.documentElement
    if (!isFullscreen.value) {
      showPageBoundaryMessage('浏览器未进入全屏，仍在预览。')
    }
  } catch (error) {
    console.error('进入全屏放映失败:', error)
    isFullscreen.value = false
    showPageBoundaryMessage('无法进入全屏放映，请允许浏览器全屏后重试。')
  }
}

const exitSlideshow = async (): Promise<void> => {
  if (!document.fullscreenElement) {
    isFullscreen.value = false
    return
  }
  try {
    if (typeof document.exitFullscreen === 'function') {
      await document.exitFullscreen()
    }
    isFullscreen.value = document.fullscreenElement === document.documentElement
  } catch (error) {
    console.error('退出全屏放映失败:', error)
    showPageBoundaryMessage('退出全屏失败，请按 Esc 或使用浏览器退出全屏。')
  }
}

function showMissingPage(pageNumber: number): void {
  showPageBoundaryMessage(`没有第 ${pageNumber} 页`)
}

function resetGotoPageBuffer(): void {
  if (gotoPageTimer !== undefined) {
    window.clearTimeout(gotoPageTimer)
    gotoPageTimer = undefined
  }
  gotoPageBuffer = ''
}

async function commitGotoPageBuffer(): Promise<void> {
  const raw = gotoPageBuffer
  resetGotoPageBuffer()
  if (!raw) {
    return
  }
  const pageNumber = Number(raw)
  const jumped = await goToPageNumber(pageNumber)
  if (!jumped) {
    showMissingPage(pageNumber)
  }
}

function handleGotoPageDigit(digit: number): void {
  if (totalPages.value <= 9) {
    if (digit === 0) {
      return
    }
    void goToPageNumber(digit).then((jumped) => {
      if (!jumped) {
        showMissingPage(digit)
      }
    })
    return
  }
  if (gotoPageBuffer.length >= 2) {
    gotoPageBuffer = ''
  }
  gotoPageBuffer += String(digit)
  showPageBoundaryMessage(`跳转到第 ${gotoPageBuffer} 页…`)
  if (gotoPageTimer !== undefined) {
    window.clearTimeout(gotoPageTimer)
  }
  gotoPageTimer = window.setTimeout(() => {
    void commitGotoPageBuffer()
  }, GOTO_PAGE_BUFFER_DURATION)
}

const handleKeydown = (event: KeyboardEvent): void => {
  if (isEditableKeyboardTarget(event.target)) {
    return
  }

  if (event.key === 'Escape') {
    if (isShortcutsModalVisible.value) {
      event.preventDefault()
      isShortcutsModalVisible.value = false
      return
    }
    if (isExportDialogVisible.value && !exportDialogComponent.value) {
      event.preventDefault()
      closeExportDialogFallback()
      return
    }
  }

  const command = resolveKeyboardCommand(event, keyboardContext.value)
  if (!command) {
    return
  }

  const target = event.target as HTMLElement
  const interactiveTarget = target.tagName === 'BUTTON' || target.tagName === 'A'
  if (command.action === 'next-page' && event.key === ' ' && interactiveTarget) {
    return
  }

  if (command.action === 'goto-page') {
    event.preventDefault()
    handleGotoPageDigit(command.pageNumber ?? 0)
    return
  }

  resetGotoPageBuffer()
  event.preventDefault()

  switch (command.action) {
    case 'next-page':
      void handleNextPageAction()
      break
    case 'previous-page':
      void handlePreviousPageAction()
      break
    case 'first-page':
      void goToFirstPage().then((jumped) => {
        if (!jumped) {
          showPageBoundaryMessage('当前没有可放映页面')
        }
      })
      break
    case 'last-page':
      void goToLastPage().then((jumped) => {
        if (!jumped) {
          showPageBoundaryMessage('当前没有可放映页面')
        }
      })
      break
    case 'open-card-mode':
      openCardMode()
      break
    case 'enter-slideshow':
      void enterSlideshow()
      break
    case 'open-presenter':
      openPresenterMode()
      break
    case 'close-card-mode':
      isCardModeVisible.value = false
      break
    case 'toggle-shortcuts':
      toggleShortcutsModal()
      break
  }
}

const handleFullscreenChange = (): void => {
  const element = document.fullscreenElement
  if (element === document.documentElement) {
    isFullscreen.value = true
    isCardModeVisible.value = false
    isExportDialogVisible.value = false
    isShortcutsModalVisible.value = false
    return
  }
  if (!element) {
    isFullscreen.value = false
  }
}

/** 按需加载导出弹窗；失败时不缓存 rejected Promise，确保用户可重试。 */
const loadExportDialog = async (): Promise<void> => {
  if (exportDialogComponent.value) {
    exportDialogLoadState.value = 'ready'
    return
  }
  if (exportDialogLoadPromise) {
    return exportDialogLoadPromise
  }

  exportDialogLoadState.value = 'loading'
  exportDialogLoadError.value = ''
  const loader = props.exportDialogLoader ?? (() => import('@/runtime-shell/export/ExportDialog.vue'))
  exportDialogLoadPromise = loader()
    .then((mod) => {
      exportDialogComponent.value = mod.default
      exportDialogLoadState.value = 'ready'
    })
    .catch((error) => {
      const normalized = error instanceof Error ? error : new Error('导出面板加载失败')
      exportDialogLoadState.value = 'error'
      exportDialogLoadError.value = normalized.message
      handleExportError(normalized)
    })
    .finally(() => {
      exportDialogLoadPromise = null
    })
  return exportDialogLoadPromise
}

watch([exportDialogComponent, isExportDialogVisible, isFullscreen], ([component, visible, fullscreen]) => {
  if (component && visible && !fullscreen) {
    hasMountedExportDialog.value = true
  }
})

const showExportDialog = (): void => {
  if (isFullscreen.value) {
    return
  }
  isExportDialogVisible.value = true
  if (!exportDialogComponent.value) {
    void loadExportDialog()
  }
}

const closeExportDialogFallback = (): void => {
  isExportDialogVisible.value = false
}

const retryLoadExportDialog = (): void => {
  if (!isFullscreen.value) {
    void loadExportDialog()
  }
}

const openCardMode = (): void => {
  if (shouldShowCardModeButton.value) {
    isCardModeVisible.value = true
  }
}

const selectCardPage = async (path: string): Promise<void> => {
  await router.push({
    path,
    query: { ...router.currentRoute.value.query, runtimeMode: 'normal' },
  })
  await enterSlideshow()
}

const openPresenterMode = (): void => {
  if (!shouldShowPresenterButton.value) {
    showPageBoundaryMessage('当前项目没有可演讲页面')
    return
  }

  session.stopPlayback?.()
  void exitSlideshow()
  const currentPath = normalizePresenterRoutePath(router.currentRoute.value.path)
  const channelId = createPresenterChannelId()
  const displayWindow = openPresenterDisplayWindow(channelId, currentPath)

  const presenterQuery: Record<string, string> = {
    channel: channelId,
    route: currentPath,
  }
  if (!displayWindow) {
    presenterQuery.displayBlocked = '1'
  }

  void router.push({
    path: currentPath,
    query: { ...router.currentRoute.value.query, ...presenterQuery, route: undefined, runtimeMode: 'presenter' },
  })
}

const handleExportError = (error: Error): void => {
  console.error('导出失败:', error)
}

onMounted(() => {
  document.addEventListener('fullscreenchange', handleFullscreenChange)
  document.addEventListener('keydown', handleKeydown)
  handleResize()
  window.addEventListener('resize', handleResize)
})

watch(
  configuredMenuMode,
  (menuMode) => {
    if (!readRuntimePreference('menuMode', '')) currentMenuMode.value = menuMode
  },
  { immediate: true }
)

onUnmounted(() => {
  if (pageBoundaryMessageTimer !== undefined) {
    window.clearTimeout(pageBoundaryMessageTimer)
  }
  resetGotoPageBuffer()
  document.removeEventListener('fullscreenchange', handleFullscreenChange)
  document.removeEventListener('keydown', handleKeydown)
  window.removeEventListener('resize', handleResize)
})

/**
 * 计算缩放比例。
 * 说明：根据屏幕尺寸与布局占位计算最适合的等比缩放比例，最大不超过 3 倍。
 */
const scaleRatio = computed(() => {
  const sidebarWidth = isSidebarMenuVisible.value
    ? (isMobileViewport.value
      ? SIDEBAR_COLLAPSED_WIDTH
      : (isCollapsed.value ? SIDEBAR_COLLAPSED_WIDTH : SIDEBAR_EXPANDED_WIDTH))
    : 0
  const reservedBottomHeight = isFullscreen.value
    ? 0
    : (isBottomPreviewMode.value
      ? effectiveBottomPreviewRailHeight.value + BOTTOM_PREVIEW_BOTTOM_OFFSET + BOTTOM_PREVIEW_PAGE_GAP + FLOATING_HUD_RESERVED_HEIGHT
      : FLOATING_HUD_RESERVED_HEIGHT)

  const availableWidth = isFullscreen.value
    ? screenWidth.value
    : Math.max(0, screenWidth.value - sidebarWidth - PADDING_SIZE)
  const availableHeight = isFullscreen.value
    ? screenHeight.value
    : Math.max(0, screenHeight.value - PADDING_SIZE - reservedBottomHeight)

  const scaleX = availableWidth / pageViewport.value.width
  const scaleY = availableHeight / pageViewport.value.height
  return Math.min(scaleX, scaleY, 3)
})
</script>

<style scoped>
.responsive-layout {
  position: relative;
  display: flex;
  height: 100vh;
  background-color: var(--shell-bg-stage, #11141b);
  transition: background-color 0.25s ease;
  overflow: hidden;
}

.responsive-layout--fullscreen {
  position: fixed;
  top: 0;
  left: 0;
  width: 100vw;
  height: 100vh;
  z-index: 9999;
  background: var(--shell-bg-fullscreen, #050709);
}

.sidebar-wrapper {
  position: relative;
  z-index: var(--shell-z-nav, 100);
  flex-shrink: 0;
}

.sidebar-wrapper--mobile-open {
  position: fixed;
  top: 0;
  left: 0;
  bottom: 0;
  z-index: var(--shell-z-overlay, 300);
}

.sidebar-mobile-backdrop {
  position: fixed;
  inset: 0;
  background: var(--shell-backdrop, rgba(5, 7, 9, 0.68));
  backdrop-filter: blur(4px);
}

.main-content {
  position: relative;
  flex: 1;
  min-width: 0;
  height: 100vh;
  display: flex;
  align-items: center;
  justify-content: center;
  overflow: hidden;
  background: radial-gradient(circle at 50% 35%, var(--shell-stage-glow, rgba(99, 102, 241, 0.06)), transparent 62%), var(--shell-bg-stage, #11141b);
  padding: 1.75rem 1.75rem 4.25rem;
  box-sizing: border-box;
}

.main-content--bottom-preview {
  padding-bottom: 3.75rem;
}

.main-content--fullscreen {
  width: 100vw;
  height: 100vh;
  padding: 0;
  background: var(--shell-bg-fullscreen, #050709);
  justify-content: center;
  align-items: center;
}

.page-boundary-hint {
  position: fixed;
  top: 1rem;
  left: 50%;
  z-index: var(--shell-z-toast, 500);
  max-width: min(420px, calc(100vw - 2rem));
  transform: translateX(-50%);
  padding: 0.5rem 0.875rem;
  border: 1px solid var(--shell-accent-border, rgba(129, 140, 248, 0.5));
  border-radius: var(--shell-radius-pill, 9999px);
  background: var(--shell-surface-glass-strong, rgba(16, 20, 29, 0.92));
  color: var(--shell-text-primary, #f1f5f9);
  font-size: 13px;
  line-height: 1.4;
  text-align: center;
  box-shadow: var(--shell-shadow-float, 0 14px 36px rgba(0, 0, 0, 0.45));
  backdrop-filter: blur(14px);
  pointer-events: none;
}

.page-boundary-hint-enter-active,
.page-boundary-hint-leave-active {
  transition: opacity 0.16s ease, transform 0.16s ease;
}

.page-boundary-hint-enter-from,
.page-boundary-hint-leave-to {
  opacity: 0;
  transform: translate(-50%, -6px);
}

.page-content-wrapper {
  position: relative;
  width: 100%;
  height: 100%;
  display: flex;
  align-items: center;
  justify-content: center;
}

.runtime-page-print-source {
  width: 100%;
  height: 100%;
  overflow: hidden;
}

.runtime-page-print-source > * {
  width: 100%;
  height: 100%;
}

.bottom-preview-wrapper {
  position: absolute;
  left: 1rem;
  right: 1rem;
  bottom: 0.75rem;
  height: var(--bottom-preview-shell-height);
  box-sizing: border-box;
  z-index: var(--shell-z-nav, 100);
  padding: 6px 10px 7px;
  border-radius: var(--shell-radius-lg, 14px);
  background: var(--shell-surface-glass-strong, rgba(16, 20, 29, 0.92));
  border: 1px solid var(--shell-border-strong, rgba(255, 255, 255, 0.16));
  box-shadow: var(--shell-shadow-float, 0 14px 36px rgba(0, 0, 0, 0.45));
  backdrop-filter: blur(18px) saturate(1.15);
}

.bottom-preview-wrapper--collapsed {
  left: 50%;
  right: auto;
  height: var(--bottom-preview-shell-height);
  transform: translateX(-50%);
  padding: 0;
  background: transparent;
  border: none;
  box-shadow: none;
  backdrop-filter: none;
}

.card-mode-fade-enter-active,
.card-mode-fade-leave-active {
  transition: opacity 0.18s ease-out;
}

.card-mode-fade-enter-from,
.card-mode-fade-leave-to {
  opacity: 0;
}

@media (max-width: 768px) {
  .responsive-layout--mobile .sidebar-wrapper {
    width: 64px;
  }

  .main-content {
    padding: 0.875rem 0.875rem 4rem;
  }

  .bottom-preview-wrapper {
    left: 0.75rem;
    right: 0.75rem;
    bottom: 0.625rem;
  }

  .bottom-preview-wrapper--collapsed {
    left: 50%;
    right: auto;
  }
}
</style>
