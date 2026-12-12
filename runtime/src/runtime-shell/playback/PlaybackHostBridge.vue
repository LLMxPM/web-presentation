<!-- 文件功能：全屏放映控制条，提供翻页、保持/释放、静音、细进度条、自动淡出、隐匿光标与快捷键入口。 -->
<template>
  <div v-if="errorMessage" class="runtime-playback-error" role="alert">{{ errorMessage }}</div>

  <div
    v-if="snapshot && snapshot.total > 0"
    class="runtime-playback-progress"
    data-testid="playback-progress-bar"
    aria-hidden="true"
  >
    <div class="runtime-playback-progress__fill" :style="{ width: `${progressPercent}%` }"></div>
  </div>

  <div
    ref="controlsElement"
    class="runtime-playback-controls"
    role="group"
    aria-label="放映控制"
    :data-wake-lock="wakeLockState"
    :class="{ 'runtime-playback-controls--hidden': !controlsShown }"
  >
    <template v-if="snapshot">
      <button
        type="button"
        class="runtime-playback-controls__button"
        aria-label="上一页"
        title="上一页"
        :disabled="!canGoPrevious"
        @click="goPrevious"
      >
        <ChevronLeft :size="16" />
      </button>
      <button
        type="button"
        class="runtime-playback-controls__button runtime-playback-controls__button--mode"
        data-testid="playback-hold-toggle"
        :title="snapshot.held ? '释放后重新计算本页停留，页面动画持续播放' : '保持当前页，页面动画持续播放'"
        :aria-pressed="snapshot.held"
        @click="toggleHold"
      >
        <Hand v-if="snapshot.held" :size="14" />
        <Timer v-else :size="14" />
        <span class="runtime-playback-controls__label">{{ snapshot.held ? '释放本页' : '保持本页' }}</span>
      </button>
      <button
        type="button"
        class="runtime-playback-controls__button"
        aria-label="下一页"
        title="下一页"
        :disabled="!canGoNext"
        @click="goNext"
      >
        <ChevronRight :size="16" />
      </button>
      <span class="runtime-playback-controls__divider" aria-hidden="true"></span>
      <button
        type="button"
        class="runtime-playback-controls__button"
        :aria-label="muted ? '取消静音' : '静音'"
        :title="muted ? '取消静音 (M)' : '静音 (M)'"
        :aria-pressed="muted"
        data-testid="playback-mute-toggle"
        @click="toggleMute"
      >
        <VolumeX v-if="muted" :size="14" />
        <Volume2 v-else :size="14" />
        <span class="runtime-playback-controls__label">{{ muted ? '已静音' : '静音' }}</span>
      </button>
      <span class="runtime-playback-controls__page">{{ snapshot.index + 1 }} / {{ snapshot.total }}</span>
      <span class="runtime-playback-controls__state">{{ stateLabel }}</span>
      <span class="runtime-playback-controls__remaining" data-testid="playback-remaining">{{ remainingLabel }}</span>
      <button
        v-if="snapshot.state === 'failed'"
        type="button"
        class="runtime-playback-controls__button runtime-playback-controls__button--primary"
        @click="retry"
      >
        <RotateCcw :size="14" />
        <span>重试当前页</span>
      </button>
      <button
        v-if="snapshot.state === 'ended'"
        type="button"
        class="runtime-playback-controls__button runtime-playback-controls__button--primary"
        @click="start"
      >
        <Play :size="14" />
        <span>重新开始</span>
      </button>
    </template>
    <span v-else class="runtime-playback-controls__state">当前项目未启用有效的放映配置</span>
    <span class="runtime-playback-controls__divider" aria-hidden="true"></span>
    <button
      type="button"
      class="runtime-playback-controls__button"
      data-testid="playback-shortcuts-button"
      title="快捷键 (?)"
      aria-label="快捷键"
      @click="emit('shortcuts')"
    >
      <Keyboard :size="14" />
    </button>
    <button
      type="button"
      class="runtime-playback-controls__button"
      data-testid="playback-theme-toggle"
      :title="shellThemeTitle"
      :aria-label="shellThemeLabel"
      @click="cycleShellTheme"
    >
      <Sun v-if="preference === 'light'" :size="14" />
      <Moon v-else-if="preference === 'dark'" :size="14" />
      <SunMoon v-else :size="14" />
    </button>
    <button
      v-if="presenterAvailable"
      type="button"
      class="runtime-playback-controls__button"
      title="演讲模式 (Shift+P)"
      aria-label="进入演讲模式"
      @click="emit('presenter')"
    >
      <Monitor :size="14" />
    </button>
    <button
      type="button"
      class="runtime-playback-controls__button"
      title="退出放映 (Esc)"
      aria-label="退出放映"
      @click="emit('exit')"
    >
      <Minimize2 :size="14" />
    </button>
  </div>
</template>
<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import {
  ChevronLeft,
  ChevronRight,
  Hand,
  Keyboard,
  Minimize2,
  Monitor,
  Moon,
  Play,
  RotateCcw,
  Sun,
  SunMoon,
  Timer,
  Volume2,
  VolumeX,
} from '@lucide/vue'
import { useShellTheme } from '@/core/composables/useShellTheme'
import { getRuntimeSession } from '@/core/router/runtime-session'
import { isEditableKeyboardTarget } from '@/runtime-shell/keyboard/keyboard-map'
import { usePlaybackHost } from './usePlaybackHost'
import type { DeckState } from './deck-types'

withDefaults(defineProps<{ presenterAvailable?: boolean }>(), { presenterAvailable: false })
const emit = defineEmits<{ presenter: []; exit: []; shortcuts: [] }>()
const { snapshot, errorMessage, wakeLockState, muted, canGoPrevious, canGoNext,
  start, stop, retry, goPrevious, goNext, toggleHold, toggleMute, refresh } = usePlaybackHost({ startOnMount: true })
const session = getRuntimeSession(useRouter())
const { preference, shellThemeLabel, shellThemeTitle, cycleShellTheme } = useShellTheme()

/** 快捷键只改变保持或静音，不提供 Scene 暂停。 */
function handleKeydown(event: KeyboardEvent): void {
  if (event.altKey || event.ctrlKey || event.metaKey || event.repeat || isEditableKeyboardTarget(event.target)) return
  if (event.key.toLowerCase() === 'm') { event.preventDefault(); toggleMute() }
}
onMounted(() => { session.stopPlayback = stop; document.addEventListener('keydown', handleKeydown) })
onBeforeUnmount(() => { if (session.stopPlayback === stop) session.stopPlayback = null; document.removeEventListener('keydown', handleKeydown) })

const STATE_LABELS: Record<DeckState, string> = {
  stopped: '已停止',
  preparing: '准备中',
  playing: '放映中',
  ended: '已结束',
  blocked: '等待页面恢复',
  failed: '错误',
}
const stateLabel = computed(() => snapshot.value?.suspended ? '后台暂挂' : snapshot.value ? STATE_LABELS[snapshot.value.state] : '')

/** 计算底部细进度条百分比。 */
const progressPercent = computed(() => {
  const value = snapshot.value
  if (!value || value.total <= 0) return 0
  return Math.min(100, Math.max(0, ((value.index + 1) / value.total) * 100))
})

/** 指针进入窗口底部多高时唤出控制条。 */
const CONTROLS_REVEAL_ZONE_PX = 120
const INITIAL_REVEAL_DURATION_MS = 2500
const CURSOR_IDLE_HIDE_MS = 3000

const controlsElement = ref<HTMLElement | null>(null)
/** 进入放映时短暂展示，随后自动淡出；指针移入底部区域重新唤出。 */
const controlsVisible = ref(true)
let initialRevealTimer: ReturnType<typeof setTimeout> | undefined
let cursorIdleTimer: ReturnType<typeof setTimeout> | undefined

/** 暂停、错误、受阻与结束态保留控制条，保证恢复与退出入口始终可见。 */
const controlsPinned = computed(() => {
  const current = snapshot.value
  if (!current) return true
  return current.held || current.state === 'failed'
    || current.state === 'blocked' || current.state === 'ended'
})
const controlsShown = computed(() => controlsVisible.value || controlsPinned.value)

/** 判断指针是否位于窗口底部的控制条唤出区域。 */
function isPointerInRevealZone(event: PointerEvent): boolean {
  const revealZone = Math.min(CONTROLS_REVEAL_ZONE_PX, window.innerHeight * 0.35)
  return window.innerHeight - event.clientY <= revealZone
}

/** 恢复光标可见并重新安排静置隐匿计时。 */
function scheduleCursorHide(inRevealZone: boolean): void {
  document.documentElement.style.cursor = ''
  if (cursorIdleTimer) {
    clearTimeout(cursorIdleTimer)
    cursorIdleTimer = undefined
  }
  if (inRevealZone || controlsPinned.value) {
    return
  }
  cursorIdleTimer = setTimeout(() => {
    document.documentElement.style.cursor = 'none'
  }, CURSOR_IDLE_HIDE_MS)
}

/** 取消入场自动淡出定时器。 */
function clearInitialRevealTimer(): void {
  if (initialRevealTimer) {
    clearTimeout(initialRevealTimer)
    initialRevealTimer = undefined
  }
}

/** 指针在窗口内移动时按所在区域显示或隐藏控制条。 */
function handlePointerMove(event: PointerEvent): void {
  clearInitialRevealTimer()
  const inZone = isPointerInRevealZone(event)
  controlsVisible.value = inZone
  scheduleCursorHide(inZone)
}

/** 触摸或点击同样按落点唤醒控制条。 */
function handlePointerDown(event: PointerEvent): void {
  clearInitialRevealTimer()
  const inZone = isPointerInRevealZone(event)
  controlsVisible.value = inZone
  scheduleCursorHide(inZone)
}

/** 指针移出窗口或窗口失焦时收起控制条并恢复光标。 */
function hideControls(): void {
  clearInitialRevealTimer()
  controlsVisible.value = false
  if (cursorIdleTimer) {
    clearTimeout(cursorIdleTimer)
    cursorIdleTimer = undefined
  }
  document.documentElement.style.cursor = ''
}

/** 键盘聚焦到控制条时保持可见；焦点移出后按指针离开处理。 */
function handleControlsFocusIn(): void {
  clearInitialRevealTimer()
  controlsVisible.value = true
  document.documentElement.style.cursor = ''
  if (cursorIdleTimer) {
    clearTimeout(cursorIdleTimer)
    cursorIdleTimer = undefined
  }
}

function handleControlsFocusOut(event: FocusEvent): void {
  const nextTarget = event.relatedTarget as Node | null
  if (nextTarget && controlsElement.value?.contains(nextTarget)) return
  controlsVisible.value = false
}

onMounted(() => {
  window.addEventListener('pointermove', handlePointerMove, { passive: true })
  window.addEventListener('pointerdown', handlePointerDown, { passive: true })
  document.documentElement.addEventListener('pointerleave', hideControls)
  window.addEventListener('blur', hideControls)
  const element = controlsElement.value
  element?.addEventListener('focusin', handleControlsFocusIn)
  element?.addEventListener('focusout', handleControlsFocusOut)

  initialRevealTimer = setTimeout(() => {
    controlsVisible.value = false
  }, INITIAL_REVEAL_DURATION_MS)
  scheduleCursorHide(false)
})

onBeforeUnmount(() => {
  clearInitialRevealTimer()
  if (cursorIdleTimer) {
    clearTimeout(cursorIdleTimer)
    cursorIdleTimer = undefined
  }
  document.documentElement.style.cursor = ''
  window.removeEventListener('pointermove', handlePointerMove)
  window.removeEventListener('pointerdown', handlePointerDown)
  document.documentElement.removeEventListener('pointerleave', hideControls)
  window.removeEventListener('blur', hideControls)
  const element = controlsElement.value
  element?.removeEventListener('focusin', handleControlsFocusIn)
  element?.removeEventListener('focusout', handleControlsFocusOut)
})

const remainingLabel = computed(() => {
  const value = snapshot.value
  if (!value || ['ended', 'failed', 'stopped'].includes(value.state)) return '—'
  if (value.held) return '保持当前页'
  if (value.advanceMode === 'manual') return '本页手动'
  if (value.waitingForScene) return '等待完成'
  return `${Math.ceil(value.remainingMs / 1000)} 秒`
})

let tickTimer: ReturnType<typeof setInterval> | undefined
/** 控制条只刷新显示，不参与自动推进。 */
function syncTicker(): void {
  clearInterval(tickTimer)
  tickTimer = undefined
  if (snapshot.value && ['playing', 'blocked'].includes(snapshot.value.state) && !snapshot.value.held && !snapshot.value.suspended) {
    tickTimer = setInterval(refresh, 250)
  }
}
watch(() => [snapshot.value?.state, snapshot.value?.held, snapshot.value?.suspended], syncTicker, { immediate: true })
onBeforeUnmount(() => clearInterval(tickTimer))
</script>
<style scoped>
.runtime-playback-error {
  position: fixed;
  top: 16px;
  left: 50%;
  transform: translateX(-50%);
  z-index: var(--shell-z-toast, 500);
  max-width: min(680px, calc(100vw - 32px));
  padding: 10px 18px;
  background: var(--shell-surface-glass-strong, rgba(16, 20, 29, 0.92));
  color: var(--shell-danger, #f87171);
  border: 1px solid var(--shell-danger-border, rgba(248, 113, 113, 0.42));
  border-radius: var(--shell-radius-md, 10px);
  box-shadow: var(--shell-shadow-float, 0 14px 36px rgba(0, 0, 0, 0.45));
  backdrop-filter: blur(14px);
  font-size: 13px;
  text-align: center;
}

.runtime-playback-progress {
  position: fixed;
  left: 0;
  right: 0;
  bottom: 0;
  height: 2px;
  z-index: var(--shell-z-playback, 200);
  background: var(--shell-control-bg, rgba(255, 255, 255, 0.08));
  pointer-events: none;
}

.runtime-playback-progress__fill {
  height: 100%;
  background: var(--shell-accent, #6366f1);
  opacity: 0.72;
  transition: width 240ms ease;
}

.runtime-playback-controls {
  position: fixed;
  left: 50%;
  bottom: 20px;
  transform: translateX(-50%);
  z-index: var(--shell-z-playback, 200);
  display: flex;
  align-items: center;
  gap: 6px;
  max-width: calc(100vw - 24px);
  padding: 6px 10px;
  color: var(--shell-text-primary, #f1f5f9);
  background: var(--shell-surface-glass, rgba(16, 20, 29, 0.82));
  border: 1px solid var(--shell-border-strong, rgba(255, 255, 255, 0.16));
  border-radius: var(--shell-radius-pill, 9999px);
  box-shadow: var(--shell-shadow-float, 0 14px 36px rgba(0, 0, 0, 0.45));
  backdrop-filter: blur(16px);
  font-size: 13px;
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
  transition: opacity 180ms ease, transform 180ms ease;
}

.runtime-playback-controls--hidden {
  opacity: 0;
  transform: translate(-50%, 10px);
  pointer-events: none;
}

@media (prefers-reduced-motion: reduce) {
  .runtime-playback-controls {
    transition: none;
  }
}

.runtime-playback-controls__button {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 5px;
  min-width: var(--shell-control-md, 32px);
  height: var(--shell-control-md, 32px);
  padding: 0 9px;
  color: var(--shell-text-secondary, #cbd5e1);
  background: var(--shell-control-bg, rgba(255, 255, 255, 0.08));
  border: 1px solid transparent;
  border-radius: var(--shell-radius-pill, 9999px);
  cursor: pointer;
  font-size: 12px;
  font-weight: 500;
  transition: background-color 150ms ease, color 150ms ease;
}

.runtime-playback-controls__button:hover:not(:disabled) {
  background: var(--shell-surface-active, rgba(255, 255, 255, 0.14));
  color: var(--shell-text-primary, #f1f5f9);
}

.runtime-playback-controls__button:disabled {
  opacity: 0.32;
  cursor: not-allowed;
}

.runtime-playback-controls__button--primary {
  background: var(--shell-accent, #6366f1);
  color: #ffffff;
}

.runtime-playback-controls__button--primary:hover:not(:disabled) {
  background: var(--shell-accent-hover, #4f46e5);
}

.runtime-playback-controls__button--mode {
  min-width: 4rem;
}

.runtime-playback-controls__button:focus-visible {
  outline: 2px solid var(--shell-accent-text, #a5b4fc);
  outline-offset: 2px;
}

.runtime-playback-controls__divider {
  width: 1px;
  height: 16px;
  background: var(--shell-border, rgba(255, 255, 255, 0.09));
}

.runtime-playback-controls__page {
  padding: 0 4px;
  font-weight: 600;
  color: var(--shell-text-primary, #f1f5f9);
}

.runtime-playback-controls__state {
  color: var(--shell-text-muted, #94a3b8);
  font-size: 12px;
}

.runtime-playback-controls__remaining {
  min-width: 4.5em;
  text-align: right;
  color: var(--shell-text-secondary, #cbd5e1);
  font-size: 12px;
}

@media (max-width: 768px) {
  .runtime-playback-controls {
    gap: 4px;
    padding: 5px 8px;
  }

  .runtime-playback-controls__label,
  .runtime-playback-controls__state {
    display: none;
  }

  .runtime-playback-controls__button--mode {
    min-width: var(--shell-control-md, 32px);
  }
}
</style>
