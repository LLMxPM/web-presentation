<!--
  文件用途：Runtime 演讲模式观众窗口，全屏仅展示当前演讲页。
-->

<template>
  <div class="presenter-display-screen" v-bind="executionAttrs">
    <div v-if="currentPage" class="presenter-display-screen__content">
      <PresenterPageStage @started="handleTransitionStarted" />
    </div>
    <div v-else class="presenter-display-screen__waiting">
      等待演讲者控制台同步页面。
    </div>

    <section
      v-if="shouldShowFullscreenPrompt"
      class="presenter-display-screen__fullscreen-panel"
      aria-label="观众窗口全屏设置"
    >
      <div class="presenter-display-screen__fullscreen-copy">
        <p class="presenter-display-screen__fullscreen-kicker">观众窗口</p>
        <h2>选择全屏屏幕</h2>
      </div>

      <div v-if="screenOptions.length > 0" class="presenter-display-screen__screen-list">
        <button
          v-for="option in screenOptions"
          :key="option.id"
          class="presenter-display-screen__screen-button"
          type="button"
          :data-screen-index="option.index"
          @click="enterFullscreenOnScreen(option.screen)"
        >
          <span>{{ option.label }}</span>
          <small>{{ option.description }}</small>
        </button>
      </div>

      <button
        v-else-if="isScreenDetectionSupported"
        class="presenter-display-screen__fullscreen-action"
        type="button"
        title="授权检测屏幕"
        data-testid="presenter-display-detect-screens"
        :disabled="isScreenDetectionPending"
        @click="requestScreenOptions"
      >
        {{ isScreenDetectionPending ? '正在检测屏幕' : '授权检测屏幕' }}
      </button>

      <button
        v-else
        class="presenter-display-screen__fullscreen-action"
        type="button"
        title="当前窗口全屏"
        @click="enterCurrentWindowFullscreen"
      >
        当前窗口全屏
      </button>

      <button
        v-if="screenOptions.length > 0"
        class="presenter-display-screen__fallback-action"
        type="button"
        @click="enterCurrentWindowFullscreen"
      >
        当前窗口全屏
      </button>

      <button
        v-if="isScreenDetectionSupported && screenOptions.length === 0"
        class="presenter-display-screen__fallback-action"
        type="button"
        @click="enterCurrentWindowFullscreen"
      >
        当前窗口全屏
      </button>
    </section>

    <div
      v-if="isInFullscreen"
      ref="localControlsEl"
      class="presenter-display-screen__local-controls"
      :class="{ 'presenter-display-screen__local-controls--hidden': !localControlsShown }"
      @focusin="handleLocalFocusIn"
      @focusout="handleLocalFocusOut"
    >
      <button
        type="button"
        class="presenter-display-screen__local-btn"
        data-testid="presenter-display-play"
        @click="localPlay"
      >
        <Play :size="13" />
        <span>播放 / 重试</span>
      </button>
      <button
        type="button"
        class="presenter-display-screen__local-btn"
        @click="toggleMute"
      >
        <VolumeX v-if="audioMuted" :size="13" />
        <Volume2 v-else :size="13" />
        <span>{{ audioMuted ? '取消静音' : '静音' }}</span>
      </button>
    </div>
    <p v-if="playbackErrorMessage" class="presenter-display-screen__playback-warning" role="alert">
      {{ playbackErrorMessage }}
    </p>

    <p v-if="fullscreenMessage" class="presenter-display-screen__warning">
      {{ fullscreenMessage }}
    </p>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { Play, Volume2, VolumeX } from '@lucide/vue'
import { executionAttributes, provideRuntimeExecutionScope } from '@/core/execution/execution-scope'

import type { TransitionStartedEvent } from '@/core/types/page-transition'
import { useAudioCues } from '@/runtime-shell/audio/useAudioCues'
import { usePlaybackHost } from '@/runtime-shell/playback/usePlaybackHost'
import PresenterPageStage from './PresenterPageStage.vue'
import { usePresenterController } from '@/runtime-shell/presenter/usePresenterController'
import { runtimeAudioBus } from '@/core/audio/runtime-audio-bus'
import type { PresenterSyncIntentAction } from './presenter-sync-protocol'

interface PresenterDetailedScreen {
  availLeft: number
  availTop: number
  availWidth: number
  availHeight: number
  isPrimary?: boolean
  label?: string
}

interface PresenterScreenDetails {
  currentScreen?: PresenterDetailedScreen
  screens: PresenterDetailedScreen[]
}

interface PresenterWindowWithScreenDetails extends Window {
  getScreenDetails?: () => Promise<PresenterScreenDetails>
}

interface PresenterFullscreenOptions extends FullscreenOptions {
  screen?: PresenterDetailedScreen
}

interface PresenterFullscreenElement extends HTMLElement {
  requestFullscreen: (options?: PresenterFullscreenOptions) => Promise<void>
}

interface PresenterScreenOption {
  id: string
  index: number
  label: string
  description: string
  screen: PresenterDetailedScreen
}

const route = useRoute()
// 观众窗口是普通放映主画布；独占 Scene 与 Deck 调度。
const execution = provideRuntimeExecutionScope('presentation')
const executionAttrs = computed(() => executionAttributes(execution.value))
// 观众 Display 是演讲模式唯一媒体 owner；控制台仅展示预览。
const { playTransitionCue } = useAudioCues(ref(true))

/** 观众窗口每次真实翻页都播放方向 cue；控制台不会形成第二次发声。 */
function handleTransitionStarted(event: TransitionStartedEvent): void {
  playTransitionCue(event.direction)
}
const channelId = computed(() => String(route.query.channel || ''))
const initialPath = computed(() => String(route.query.route || route.path))
const isInFullscreen = ref(false)
const isFullscreenPromptDismissed = ref(false)
const isScreenDetectionPending = ref(false)
const screenOptions = ref<PresenterScreenOption[]>([])
const fullscreenMessage = ref('')
const shouldShowFullscreenPrompt = computed(() => !isInFullscreen.value && !isFullscreenPromptDismissed.value)
const isScreenDetectionSupported = computed(() => typeof getScreenDetailsApi() === 'function')
const {
  currentPage,
  postDisplayVisibility,
  updatePlayback,
  postPlaybackState,
} = usePresenterController({
  role: 'display',
  channelId: channelId.value,
  initialPath: initialPath.value,
  onIntent: handleIntent,
})

const {
  snapshot: playbackSnapshot, errorMessage: playbackErrorMessage,
  start: startPlayback, stop: stopPlayback, retry: retryPlayback,
  goNext: nextPlayback, hold: holdPlayback, release: releasePlayback,
} = usePlaybackHost()

/** 原子投影同一 Deck 快照，不传递时间位置或剩余时长。 */
function syncPlaybackPresentation(): void {
  const value = playbackSnapshot.value
  updatePlayback({ page: value?.path || currentPage.value?.path || '/', phase: value?.state ?? 'stopped', held: value?.held ?? false, issue: value?.issue ?? null })
}
watch(playbackSnapshot, syncPlaybackPresentation, { immediate: true })

/** 有限控制意图只在唯一观众宿主执行；媒体许可重试必须来自本窗口手势。 */
function handleIntent(action: PresenterSyncIntentAction): void {
  if (action === 'start' && !isInFullscreen.value) {
    fullscreenMessage.value = '请先在观众窗口进入全屏，再开始放映。'
    postDisplayVisibility('windowed', false)
    return
  }
  switch (action) {
    case 'start': startPlayback(); break
    case 'stop': stopPlayback(); break
    case 'retry': retryPlayback(); break
    case 'next': nextPlayback(); break
    case 'hold': holdPlayback(); break
    case 'release': releasePlayback(); break
  }
}
/** 当前窗口点击直接发起许可重试，不把控制台点击当成浏览器手势。 */
function localPlay(): void {
  if (playbackSnapshot.value?.state === 'failed') retryPlayback()
  else if (playbackSnapshot.value?.state === 'stopped' || playbackSnapshot.value?.state === 'ended') startPlayback()
  void runtimeAudioBus.retryBlocked()
}
/** 静音是本窗口音频选择，解除静音时立即在同一手势中尝试受阻媒体。 */
function toggleMute(): void { runtimeAudioBus.muted.value = !runtimeAudioBus.muted.value; void runtimeAudioBus.retryBlocked() }
const audioMuted = runtimeAudioBus.muted

const localControlsEl = ref<HTMLElement | null>(null)
const localControlsHovered = ref(false)
const localControlsFocused = ref(false)
const localControlsPinned = computed(() => {
  const state = playbackSnapshot.value?.state
  return state === 'blocked' || state === 'failed' || runtimeAudioBus.state.value.blocked > 0
})
const localControlsShown = computed(() =>
  localControlsHovered.value || localControlsFocused.value || localControlsPinned.value)

/** 指针移动到观众窗口右下角时唤出本地应急控件。 */
function handleLocalPointerMove(event: PointerEvent): void {
  const inCorner = window.innerWidth - event.clientX <= 260 && window.innerHeight - event.clientY <= 120
  localControlsHovered.value = inCorner
}

function handleLocalFocusIn(): void {
  localControlsFocused.value = true
}

function handleLocalFocusOut(event: FocusEvent): void {
  const next = event.relatedTarget as Node | null
  if (next && localControlsEl.value?.contains(next)) return
  localControlsFocused.value = false
}

function hideLocalControls(): void {
  localControlsHovered.value = false
}

/**
 * 请求观众窗口授权检测屏幕，并把可选屏幕展示给用户。
 * 必须由观众页内的点击触发，否则浏览器不会弹出窗口管理授权。
 */
async function requestScreenOptions(): Promise<void> {
  const getScreenDetails = getScreenDetailsApi()
  if (!getScreenDetails) {
    fullscreenMessage.value = '当前浏览器不支持屏幕选择，请使用当前窗口全屏。'
    return
  }

  isScreenDetectionPending.value = true
  fullscreenMessage.value = ''
  try {
    const details = await getScreenDetails()
    const validScreens = Array.isArray(details.screens)
      ? details.screens.filter(isValidDetailedScreen)
      : []
    if (validScreens.length === 0) {
      fullscreenMessage.value = '没有检测到可用屏幕，请使用当前窗口全屏。'
      return
    }
    screenOptions.value = validScreens.map((screen, index) => buildScreenOption(screen, index, details.currentScreen))
  } catch {
    fullscreenMessage.value = '未获得屏幕检测授权，请在观众窗口授权后重试，或使用当前窗口全屏。'
  } finally {
    isScreenDetectionPending.value = false
  }
}

/**
 * 在用户选择的屏幕上全屏。
 * @param screen 目标屏幕
 */
async function enterFullscreenOnScreen(screen: PresenterDetailedScreen): Promise<boolean> {
  return enterFullscreen(screen)
}

/**
 * 在当前窗口所在屏幕全屏。
 * @returns 是否触发成功
 */
async function enterCurrentWindowFullscreen(): Promise<boolean> {
  return enterFullscreen()
}

/**
 * 尝试把当前观众窗口切到全屏。
 * 必须由观众页内的点击触发，否则浏览器会因缺少用户手势而拒绝。
 * @param screen 可选的目标屏幕
 * @returns 是否触发成功
 */
async function enterFullscreen(screen?: PresenterDetailedScreen): Promise<boolean> {
  if (isInFullscreen.value) {
    return true
  }
  if (!document.documentElement.requestFullscreen) {
    fullscreenMessage.value = '当前环境不支持全屏 API，无法启动放映；请使用桌面版 Chrome 或 Edge。'
    return false
  }

  try {
    await requestDocumentFullscreen(screen)
    return true
  } catch {
    fullscreenMessage.value = screen
      ? '浏览器未能在所选屏幕全屏，请重试或使用当前窗口全屏。'
      : '浏览器阻止了全屏，请再次点击全屏按钮重试。'
    return false
  }
}

/**
 * 调用全屏 API；传入 screen 时使用 Window Management API 的指定屏幕全屏能力。
 * @param screen 可选的目标屏幕
 */
async function requestDocumentFullscreen(screen?: PresenterDetailedScreen): Promise<void> {
  const fullscreenElement = document.documentElement as PresenterFullscreenElement
  if (screen) {
    await fullscreenElement.requestFullscreen({ screen })
    return
  }
  await fullscreenElement.requestFullscreen()
}

/**
 * 获取当前浏览器的屏幕检测 API。
 * @returns 可调用的屏幕检测函数；不支持时为空
 */
function getScreenDetailsApi(): (() => Promise<PresenterScreenDetails>) | undefined {
  return (window as PresenterWindowWithScreenDetails).getScreenDetails
}

/**
 * 构建屏幕选择按钮展示数据。
 * @param screen 屏幕详情
 * @param index 屏幕序号
 * @param currentScreen 当前窗口所在屏幕
 * @returns 屏幕展示选项
 */
function buildScreenOption(
  screen: PresenterDetailedScreen,
  index: number,
  currentScreen?: PresenterDetailedScreen,
): PresenterScreenOption {
  const badges = [
    screen.isPrimary ? '主屏' : '',
    currentScreen && isSameDetailedScreen(screen, currentScreen) ? '当前窗口' : '',
  ].filter(Boolean)
  const fallbackLabel = `屏幕 ${index + 1}`
  const baseLabel = screen.label?.trim() || fallbackLabel

  return {
    id: `${index}-${screen.availLeft}-${screen.availTop}-${screen.availWidth}-${screen.availHeight}`,
    index,
    label: badges.length > 0 ? `${baseLabel} · ${badges.join(' · ')}` : baseLabel,
    description: `${Math.round(screen.availWidth)} x ${Math.round(screen.availHeight)} · ${Math.round(screen.availLeft)}, ${Math.round(screen.availTop)}`,
    screen,
  }
}

/**
 * 校验浏览器返回的屏幕详情是否可用于全屏选择。
 * @param screen 屏幕详情
 * @returns 是否有效
 */
function isValidDetailedScreen(screen: PresenterDetailedScreen): boolean {
  return Number.isFinite(screen.availLeft)
    && Number.isFinite(screen.availTop)
    && Number.isFinite(screen.availWidth)
    && Number.isFinite(screen.availHeight)
    && screen.availWidth > 0
    && screen.availHeight > 0
}

/**
 * 判断两个屏幕是否为同一块显示器。
 * @param left 左侧屏幕
 * @param right 右侧屏幕
 * @returns 是否相同
 */
function isSameDetailedScreen(left: PresenterDetailedScreen, right: PresenterDetailedScreen): boolean {
  return left.availLeft === right.availLeft
    && left.availTop === right.availTop
    && left.availWidth === right.availWidth
    && left.availHeight === right.availHeight
}

/**
 * 同步观众窗口全屏状态。
 * 进入全屏才启动放映；退出全屏立即停止任务并恢复全屏提示。
 */
function updateFullscreenState(): void {
  const element = document.fullscreenElement
  // 页面内元素（视频等）全屏不改变观众窗口接管状态。
  if (element && element !== document.documentElement) return
  const next = element === document.documentElement
  const wasFullscreen = isInFullscreen.value
  isInFullscreen.value = next
  if (next) {
    isFullscreenPromptDismissed.value = true
    fullscreenMessage.value = ''
    const state = playbackSnapshot.value?.state
    if (!wasFullscreen && (!state || state === 'stopped' || state === 'ended')) startPlayback()
  } else {
    isFullscreenPromptDismissed.value = false
    if (wasFullscreen) stopPlayback()
  }
  postDisplayVisibility(next ? 'fullscreen' : 'windowed', next)
}

onMounted(() => {
  updateFullscreenState()
  // 通道在控制器 onMounted 中建立；此后再上报初始停止状态。
  postPlaybackState()
  document.addEventListener('fullscreenchange', updateFullscreenState)
  window.addEventListener('beforeunload', handleBeforeUnload)
  window.addEventListener('pointermove', handleLocalPointerMove, { passive: true })
  document.documentElement.addEventListener('pointerleave', hideLocalControls)
  window.addEventListener('blur', hideLocalControls)
})

onUnmounted(() => {
  postDisplayVisibility('closed', false)
  document.removeEventListener('fullscreenchange', updateFullscreenState)
  window.removeEventListener('beforeunload', handleBeforeUnload)
  window.removeEventListener('pointermove', handleLocalPointerMove)
  document.documentElement.removeEventListener('pointerleave', hideLocalControls)
  window.removeEventListener('blur', hideLocalControls)
})

/**
 * 在窗口即将关闭时上报关闭状态。
 */
function handleBeforeUnload(): void {
  postDisplayVisibility('closed', false)
}
</script>

<style scoped>
.presenter-display-screen__local-controls {
  position: fixed;
  right: 16px;
  bottom: 16px;
  z-index: var(--shell-z-playback, 200);
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 5px 6px;
  border-radius: var(--shell-radius-pill, 9999px);
  border: 1px solid var(--shell-border-strong, rgba(255, 255, 255, 0.16));
  background: var(--shell-surface-glass, rgba(16, 20, 29, 0.82));
  box-shadow: var(--shell-shadow-float, 0 14px 36px rgba(0, 0, 0, 0.45));
  backdrop-filter: blur(14px);
  transition: opacity 180ms ease, transform 180ms ease;
}

.presenter-display-screen__local-controls--hidden {
  opacity: 0;
  transform: translateY(6px);
  pointer-events: none;
}

.presenter-display-screen__local-btn {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  height: var(--shell-control-sm, 28px);
  padding: 0 10px;
  border: 1px solid transparent;
  border-radius: var(--shell-radius-pill, 9999px);
  background: var(--shell-control-bg, rgba(255, 255, 255, 0.08));
  color: var(--shell-text-primary, #f1f5f9);
  font-size: 12px;
  font-weight: 500;
  cursor: pointer;
  transition: background-color 150ms ease;
}

.presenter-display-screen__local-btn:hover {
  background: var(--shell-control-bg-hover, rgba(255, 255, 255, 0.16));
}

.presenter-display-screen {
  position: fixed;
  inset: 0;
  z-index: var(--shell-z-overlay, 300);
  width: 100vw;
  height: 100vh;
  background: var(--shell-bg-fullscreen, #050709);
  overflow: hidden;
}

.presenter-display-screen__content {
  position: fixed;
  inset: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  overflow: hidden;
}

.presenter-display-screen__preview {
  width: 100%;
  height: 100%;
}

.presenter-display-screen__waiting {
  position: fixed;
  inset: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  color: var(--shell-text-muted, #94a3b8);
  font-size: 14px;
}

.presenter-display-screen__fullscreen-panel {
  position: fixed;
  top: 50%;
  left: 50%;
  z-index: var(--shell-z-dialog, 400);
  display: flex;
  flex-direction: column;
  gap: 0.875rem;
  border: 1px solid var(--shell-border-strong, rgba(255, 255, 255, 0.16));
  border-radius: var(--shell-radius-lg, 14px);
  width: min(520px, calc(100vw - 3rem));
  padding: 1.25rem;
  transform: translate(-50%, -50%);
  color: var(--shell-text-primary, #f1f5f9);
  background: var(--shell-surface-glass-strong, rgba(16, 20, 29, 0.92));
  box-shadow: var(--shell-shadow-dialog, 0 28px 64px rgba(0, 0, 0, 0.65));
  backdrop-filter: blur(18px);
}

.presenter-display-screen__fullscreen-copy {
  display: flex;
  flex-direction: column;
  gap: 0.25rem;
}

.presenter-display-screen__fullscreen-kicker {
  margin: 0;
  color: var(--shell-accent-text, #a5b4fc);
  font-size: 12px;
  font-weight: 700;
}

.presenter-display-screen__fullscreen-copy h2 {
  margin: 0;
  font-size: 18px;
  font-weight: 700;
  line-height: 1.35;
}

.presenter-display-screen__screen-list {
  display: grid;
  gap: 0.625rem;
  max-height: min(45vh, 360px);
  overflow: auto;
}

.presenter-display-screen__screen-button,
.presenter-display-screen__fullscreen-action,
.presenter-display-screen__fallback-action {
  display: flex;
  align-items: center;
  justify-content: center;
  border: 1px solid var(--shell-border-strong, rgba(255, 255, 255, 0.16));
  border-radius: var(--shell-radius-md, 10px);
  min-height: 2.75rem;
  padding: 0.625rem 1rem;
  color: var(--shell-text-primary, #f1f5f9);
  background: var(--shell-surface-elevated, #1c2333);
  font-size: 14px;
  font-weight: 600;
  cursor: pointer;
  transition: background-color 150ms ease, border-color 150ms ease;
}

.presenter-display-screen__screen-button {
  flex-direction: column;
  align-items: flex-start;
}

.presenter-display-screen__screen-button small {
  margin-top: 0.25rem;
  color: var(--shell-text-muted, #94a3b8);
  font-size: 12px;
  font-weight: 500;
}

.presenter-display-screen__fullscreen-action {
  border-color: var(--shell-accent-border, rgba(129, 140, 248, 0.5));
  background: var(--shell-accent, #6366f1);
  color: #ffffff;
}

.presenter-display-screen__fallback-action {
  min-height: 2.5rem;
  color: var(--shell-text-secondary, #cbd5e1);
  background: var(--shell-bg-console, #0d1017);
  font-size: 13px;
}

.presenter-display-screen__screen-button:hover,
.presenter-display-screen__fallback-action:hover {
  border-color: var(--shell-accent-border, rgba(129, 140, 248, 0.5));
  background: var(--shell-surface-hover, rgba(255, 255, 255, 0.08));
}

.presenter-display-screen__fullscreen-action:hover {
  background: var(--shell-accent-hover, #4f46e5);
}

.presenter-display-screen__fullscreen-action:disabled {
  cursor: progress;
  opacity: 0.64;
}

.presenter-display-screen__warning {
  position: fixed;
  right: 1rem;
  left: 1rem;
  bottom: 0.875rem;
  text-align: center;
  color: var(--shell-text-muted, #94a3b8);
  font-size: 12px;
}

.presenter-display-screen__playback-warning {
  position: fixed;
  top: 1rem;
  left: 50%;
  z-index: var(--shell-z-toast, 500);
  max-width: min(640px, calc(100vw - 2rem));
  padding: 0.625rem 1rem;
  transform: translateX(-50%);
  border: 1px solid var(--shell-danger-border, rgba(248, 113, 113, 0.42));
  border-radius: var(--shell-radius-md, 10px);
  color: var(--shell-danger, #f87171);
  background: var(--shell-surface-glass-strong, rgba(16, 20, 29, 0.92));
  box-shadow: var(--shell-shadow-float, 0 14px 36px rgba(0, 0, 0, 0.45));
  backdrop-filter: blur(12px);
  font-size: 13px;
  text-align: center;
}
</style>
