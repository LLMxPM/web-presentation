<!--
  文件用途：Runtime 暗场演讲者控制台，采用顶部状态条、中部双栏预览与备注、底部通栏导播控制坞结构。
-->

<template>
  <div class="presenter-console" v-bind="executionAttrs">
    <header class="presenter-console__header">
      <div class="presenter-console__title">
        <span class="presenter-console__kicker">演讲者控制台</span>
        <h1 class="presenter-console__heading-title">
          {{ currentPage?.title || '未找到页面' }}
        </h1>
      </div>

      <div class="presenter-console__header-actions">
        <span class="presenter-console__display-status" :class="displayStatusClass">
          <span class="presenter-console__status-dot" aria-hidden="true"></span>
          <span>观众窗口：{{ displayStatusLabel }}</span>
        </span>

        <div class="presenter-console__segmented" role="group" aria-label="控制台视图">
          <button
            type="button"
            class="presenter-console__seg-btn"
            :class="{ 'presenter-console__seg-btn--active': viewMode === 'focus' }"
            @click="viewMode = 'focus'"
          >
            单页
          </button>
          <button
            type="button"
            class="presenter-console__seg-btn"
            :class="{ 'presenter-console__seg-btn--active': viewMode === 'grid' }"
            @click="viewMode = 'grid'"
          >
            平铺
          </button>
        </div>

        <button type="button" class="presenter-console__button" @click="openDisplayWindow">
          <Monitor class="h-3.5 w-3.5" />
          <span>观众窗口</span>
        </button>

        <button
          type="button"
          class="presenter-console__button"
          data-testid="presenter-theme-toggle"
          :title="shellThemeTitle"
          :aria-label="shellThemeLabel"
          @click="cycleShellTheme"
        >
          <Sun v-if="preference === 'light'" class="h-3.5 w-3.5" />
          <Moon v-else-if="preference === 'dark'" class="h-3.5 w-3.5" />
          <SunMoon v-else class="h-3.5 w-3.5" />
          <span>{{ preference === 'light' ? '明亮' : preference === 'dark' ? '暗色' : '跟随系统' }}</span>
        </button>

        <div v-if="viewMode === 'grid'" class="presenter-console__slider-box">
          <span class="text-xs text-[var(--shell-text-muted)]">页面大小</span>
          <input
            class="w-28 accent-[var(--shell-accent)]"
            type="range"
            min="140"
            max="420"
            step="10"
            :value="tileSize"
            @input="handleTileSizeInput"
          />
          <span class="w-9 text-right text-xs font-semibold tabular-nums text-[var(--shell-text-primary)]">{{ tileSize }}</span>
        </div>

        <button type="button" class="presenter-console__button presenter-console__button--danger" @click="exitPresenterMode">
          <LogOut class="h-3.5 w-3.5" />
          <span>退出</span>
        </button>
      </div>
    </header>

    <main v-if="currentPage" class="presenter-console__body">
      <section v-if="viewMode === 'focus'" class="presenter-console__focus">
        <div class="presenter-console__current">
          <div class="presenter-console__panel-meta">
            <span>当前页 · {{ currentPage.pageNumber }} / {{ pages.length }}</span>
          </div>
          <div class="presenter-console__preview-stage">
            <div class="presenter-console__preview-shell">
              <div class="presenter-console__preview-content" inert aria-hidden="true">
                <ViewPreview :file-path="currentPage.componentPath" />
              </div>
              <div class="presenter-console__preview-shield" aria-hidden="true"></div>
            </div>
          </div>
        </div>

        <aside class="presenter-console__side">
          <section class="presenter-console__panel presenter-console__next">
            <div class="presenter-console__panel-head">
              <h2>下一页预览</h2>
              <span v-if="nextPage" class="presenter-console__badge">第 {{ nextPage.pageNumber }} 页</span>
            </div>
            <button v-if="nextPage" type="button" class="presenter-console__next-frame" @click="navigateTo(nextPage.path)">
              <div class="presenter-console__preview-shell">
                <div class="presenter-console__preview-content" inert aria-hidden="true">
                  <ViewPreview :file-path="nextPage.componentPath" />
                </div>
                <div class="presenter-console__preview-shield" aria-hidden="true"></div>
              </div>
            </button>
            <div v-else class="presenter-console__empty">已经是最后一页</div>
          </section>

          <section class="presenter-console__panel presenter-console__notes-panel">
            <div class="presenter-console__panel-head">
              <h2>演讲者备注</h2>
              <div class="presenter-console__notes-controls" role="group" aria-label="备注字号调节">
                <button
                  type="button"
                  class="presenter-console__font-btn"
                  data-testid="presenter-notes-font-decrease"
                  title="减小备注字号"
                  aria-label="减小备注字号"
                  :disabled="notesFontSize <= MIN_NOTES_FONT_SIZE"
                  @click="adjustNotesFontSize(-NOTES_FONT_STEP)"
                >
                  A-
                </button>
                <span class="presenter-console__font-value" data-testid="presenter-notes-font-size">{{ notesFontSize }}px</span>
                <button
                  type="button"
                  class="presenter-console__font-btn"
                  data-testid="presenter-notes-font-increase"
                  title="增大备注字号"
                  aria-label="增大备注字号"
                  :disabled="notesFontSize >= MAX_NOTES_FONT_SIZE"
                  @click="adjustNotesFontSize(NOTES_FONT_STEP)"
                >
                  A+
                </button>
              </div>
            </div>
            <div
              class="presenter-console__notes"
              data-testid="presenter-notes-content"
              :style="{ fontSize: `${notesFontSize}px` }"
            >
              {{ currentPage.speakerNotes || '当前页面没有填写演讲者备注。' }}
            </div>
          </section>
        </aside>
      </section>

      <PresenterPageGrid
        v-else
        :pages="pages"
        :current-path="currentPath"
        :tile-size="tileSize"
        @navigate="navigateTo"
      />
    </main>

    <div v-else class="presenter-console__fallback">
      当前项目没有可演讲页面。
    </div>

    <!-- 底部通栏导播与双计时控制坞 -->
    <footer v-if="currentPage" class="presenter-console__dock">
      <PresenterPlaybackPanel
        class="presenter-console__dock-playback"
        :playback="remotePlayback"
        :display-available="displayAvailable"
        :can-go-previous="canGoPrevious"
        :can-go-next="canGoNext"
        :page-label="`${currentPage.pageNumber} / ${pages.length}`"
        @command="handleIntent"
        @previous="goPrevious"
        @next="handleTransportNext"
      />
      <PresenterTimerPanel class="presenter-console__dock-timer" :current-path="currentPath" />
    </footer>

    <p v-if="!channelSupported" class="presenter-console__warning">
      当前浏览器不支持 BroadcastChannel，观众窗口无法联动。
    </p>

    <p v-else-if="displayWindowMessage" class="presenter-console__warning">
      {{ displayWindowMessage }}
    </p>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { executionAttributes, provideRuntimeExecutionScope } from '@/core/execution/execution-scope'
import { switchRuntimeMode } from '@/core/router/runtime-session'
import { readRuntimePreference, writeRuntimePreference } from '@/core/utils/runtime-preferences'
import { useShellTheme } from '@/core/composables/useShellTheme'
import { LogOut, Monitor, Moon, Sun, SunMoon } from '@lucide/vue'
import ViewPreview from '@/runtime-shell/preview/ViewPreview.vue'
import PresenterPageGrid from '@/runtime-shell/presenter/PresenterPageGrid.vue'
import PresenterPlaybackPanel from '@/runtime-shell/presenter/PresenterPlaybackPanel.vue'
import PresenterTimerPanel from '@/runtime-shell/presenter/PresenterTimerPanel.vue'
import { usePresenterController } from '@/runtime-shell/presenter/usePresenterController'
import type { PresenterSyncIntentAction } from '@/runtime-shell/presenter/presenter-sync-protocol'
import { openPresenterDisplayWindow } from '@/runtime-shell/presenter/presenter-window'

const NOTES_FONT_STORAGE_KEY = 'presenter.notesFontSize'
const DEFAULT_NOTES_FONT_SIZE = 18
const MIN_NOTES_FONT_SIZE = 14
const MAX_NOTES_FONT_SIZE = 28
const NOTES_FONT_STEP = 2

const route = useRoute()
const router = useRouter()
const { preference, shellThemeLabel, shellThemeTitle, cycleShellTheme } = useShellTheme()
// 控制台不是主放映画布；其中的当前/下一页小窗由 ViewPreview 进一步收紧为 thumbnail。
// 演讲者控制台只展示静态预览；唯一媒体 owner 是 audience Display 窗口。
const execution = provideRuntimeExecutionScope('interactive-preview')
const executionAttrs = computed(() => executionAttributes(execution.value))
const channelId = computed(() => String(route.query.channel || ''))
const initialPath = computed(() => String(route.query.route || route.path))
const displayWindowMessage = ref(route.query.displayBlocked === '1'
  ? '浏览器拦截了观众窗口，请允许弹窗后点击“观众窗口”重试。'
  : '')

const notesFontSize = ref(readStoredNotesFontSize())

/** 读取已保存的备注字号。 */
function readStoredNotesFontSize(): number {
  const stored = Number(readRuntimePreference(NOTES_FONT_STORAGE_KEY, ''))
  if (!Number.isFinite(stored) || stored < MIN_NOTES_FONT_SIZE || stored > MAX_NOTES_FONT_SIZE) {
    return DEFAULT_NOTES_FONT_SIZE
  }
  return stored
}

/** 调整并持久化演讲者备注字号。 */
function adjustNotesFontSize(delta: number): void {
  const next = Math.min(MAX_NOTES_FONT_SIZE, Math.max(MIN_NOTES_FONT_SIZE, notesFontSize.value + delta))
  notesFontSize.value = next
  writeRuntimePreference(NOTES_FONT_STORAGE_KEY, String(next))
}

const {
  pages,
  currentPath,
  currentPage,
  nextPage,
  canGoPrevious,
  canGoNext,
  displayStatus,
  displayAvailable,
  viewMode,
  tileSize,
  channelSupported,
  remotePlayback,
  navigateTo,
  goPrevious,
  goNext,
  setTileSize,
  postClose,
  postState,
  sendIntent,
} = usePresenterController({
  role: 'console',
  channelId: channelId.value,
  initialPath: initialPath.value,
})

const remoteHeld = computed(() => remotePlayback.value?.held ?? false)

const displayStatusLabel = computed(() => {
  switch (displayStatus.value.state) {
    case 'connected':
      return '已连接'
    case 'windowed':
      return '窗口模式'
    case 'fullscreen':
      return '全屏中'
    case 'closed':
      return '已关闭'
    default:
      return '未连接'
  }
})

const displayStatusClass = computed(() => ({
  'presenter-console__display-status--ok': displayStatus.value.state === 'connected' || displayStatus.value.state === 'windowed',
  'presenter-console__display-status--fullscreen': displayStatus.value.state === 'fullscreen',
  'presenter-console__display-status--closed': displayStatus.value.state === 'closed',
}))

/** 处理平铺尺寸输入。 */
function handleTileSizeInput(event: Event): void {
  const target = event.target as HTMLInputElement
  setTileSize(Number(target.value))
}

/** 从控制台补开观众展示窗口。 */
function openDisplayWindow(): void {
  const displayWindow = openPresenterDisplayWindow(channelId.value, currentPath.value)
  if (!displayWindow) {
    displayWindowMessage.value = '浏览器拦截了观众窗口，请允许弹窗后重试。'
    return
  }
  displayWindowMessage.value = ''
  postState()
}

/** 退出演讲模式，关闭观众窗口并回到进入演讲模式前的页面。 */
function exitPresenterMode(): void {
  postClose()
  void switchRuntimeMode(router, 'normal')
}

/** 把控制台操作转成观众窗口命令；未连接时面板已禁用按钮。 */
function handleIntent(action: PresenterSyncIntentAction): void {
  sendIntent(action)
}

/** 传输栏翻页。 */
function handleTransportNext(): void {
  goNext()
}

/** 处理控制台快捷键：空格保持/释放当前页，方向键翻页。 */
function handleKeydown(event: KeyboardEvent): void {
  const target = event.target as HTMLElement | null
  if (target?.tagName === 'INPUT' || target?.tagName === 'TEXTAREA'
    || target?.tagName === 'BUTTON' || target?.tagName === 'SELECT'
    || target?.isContentEditable) {
    return
  }
  if (event.key === ' ') {
    event.preventDefault()
    sendIntent(remoteHeld.value ? 'release' : 'hold')
    return
  }
  if (event.key === 'PageDown' || event.key === 'ArrowRight') {
    event.preventDefault()
    handleTransportNext()
    return
  }
  if (event.key === 'PageUp' || event.key === 'ArrowLeft') {
    event.preventDefault()
    goPrevious()
  }
}

onMounted(() => {
  document.addEventListener('keydown', handleKeydown)
})

onUnmounted(() => {
  document.removeEventListener('keydown', handleKeydown)
})
</script>

<style scoped>
.presenter-console {
  position: fixed;
  inset: 0;
  z-index: var(--shell-z-overlay, 300);
  display: flex;
  flex-direction: column;
  min-height: 0;
  background: var(--shell-bg-console, #0d1017);
  color: var(--shell-text-primary, #f1f5f9);
}

.presenter-console__header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 0.75rem;
  min-height: 3rem;
  padding: 0.5rem 1rem;
  border-bottom: 1px solid var(--shell-border, rgba(255, 255, 255, 0.09));
  background: var(--shell-surface, #161b26);
}

.presenter-console__title {
  display: flex;
  align-items: baseline;
  gap: 0.625rem;
  min-width: 0;
  flex: 1;
}

.presenter-console__kicker {
  flex-shrink: 0;
  font-size: 0.75rem;
  font-weight: 600;
  color: var(--shell-accent-text, #a5b4fc);
  letter-spacing: 0.04em;
}

.presenter-console__heading-title {
  margin: 0;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 0.9375rem;
  font-weight: 700;
  color: var(--shell-text-primary, #f1f5f9);
}

.presenter-console__header-actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  justify-content: flex-end;
  gap: 0.5rem;
  min-width: 0;
}

.presenter-console__segmented {
  display: inline-flex;
  align-items: center;
  padding: 2px;
  border: 1px solid var(--shell-border, rgba(255, 255, 255, 0.09));
  border-radius: var(--shell-radius-md, 10px);
  background: var(--shell-bg-console, #0d1017);
}

.presenter-console__seg-btn {
  height: 26px;
  padding: 0 10px;
  border: 0;
  border-radius: 7px;
  background: transparent;
  color: var(--shell-text-muted, #94a3b8);
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
  transition: background-color 150ms ease, color 150ms ease;
}

.presenter-console__seg-btn:hover {
  color: var(--shell-text-primary, #f1f5f9);
}

.presenter-console__seg-btn--active {
  background: var(--shell-accent, #6366f1);
  color: #ffffff;
}

.presenter-console__slider-box {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  height: var(--shell-control-md, 32px);
  padding: 0 0.625rem;
  border-radius: var(--shell-radius-md, 10px);
  border: 1px solid var(--shell-border, rgba(255, 255, 255, 0.09));
  background: var(--shell-surface-elevated, #1c2333);
}

.presenter-console__body {
  min-height: 0;
  flex: 1;
  padding: 0.75rem;
  overflow: hidden;
}

.presenter-console__focus {
  display: grid;
  grid-template-columns: minmax(0, 1.35fr) minmax(320px, 1fr);
  gap: 0.75rem;
  height: 100%;
}

.presenter-console__current,
.presenter-console__panel {
  border: 1px solid var(--shell-border, rgba(255, 255, 255, 0.09));
  border-radius: var(--shell-radius-lg, 14px);
  background: var(--shell-surface, #161b26);
  box-shadow: 0 12px 28px rgba(0, 0, 0, 0.32);
}

.presenter-console__current {
  display: flex;
  flex-direction: column;
  min-height: 0;
  padding: 0.75rem;
  overflow: hidden;
}

.presenter-console__panel-meta {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 0.5rem;
  font-size: 12px;
  font-weight: 600;
  color: var(--shell-text-muted, #94a3b8);
}

.presenter-console__preview-stage {
  flex: 1;
  min-height: 0;
  overflow: hidden;
  border-radius: var(--shell-radius-md, 10px);
  background: var(--shell-bg-stage, #11141b);
  border: 1px solid var(--shell-border, rgba(255, 255, 255, 0.09));
}

.presenter-console__preview-shell,
.presenter-console__preview-content {
  position: relative;
  width: 100%;
  height: 100%;
}

.presenter-console__preview-content {
  pointer-events: none;
}

.presenter-console__preview-shield {
  position: absolute;
  inset: 0;
  z-index: 2;
  background: transparent;
  cursor: inherit;
}

.presenter-console__side {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  grid-template-rows: minmax(190px, 0.9fr) minmax(0, 1.35fr);
  min-width: 0;
  min-height: 0;
  gap: 0.75rem;
  overflow: hidden;
}

.presenter-console__panel {
  display: flex;
  flex-direction: column;
  min-width: 0;
  min-height: 0;
  padding: 0.75rem 0.875rem;
}

.presenter-console__panel-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 0.5rem;
  flex-shrink: 0;
}

.presenter-console__panel-head h2 {
  margin: 0;
  font-size: 0.8125rem;
  font-weight: 700;
  color: var(--shell-text-primary, #f1f5f9);
}

.presenter-console__badge {
  border-radius: 999px;
  background: var(--shell-control-bg, rgba(255, 255, 255, 0.08));
  padding: 0.125rem 0.5rem;
  font-size: 0.6875rem;
  font-weight: 600;
  color: var(--shell-text-muted, #94a3b8);
}

.presenter-console__notes-controls {
  display: inline-flex;
  align-items: center;
  gap: 4px;
}

.presenter-console__font-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  height: 24px;
  min-width: 28px;
  padding: 0 6px;
  border: 1px solid var(--shell-border-strong, rgba(255, 255, 255, 0.16));
  border-radius: var(--shell-radius-sm, 6px);
  background: var(--shell-surface-elevated, #1c2333);
  color: var(--shell-text-secondary, #cbd5e1);
  font-size: 11px;
  font-weight: 700;
  cursor: pointer;
  transition: background-color 150ms ease, color 150ms ease;
}

.presenter-console__font-btn:hover:not(:disabled) {
  background: var(--shell-surface-hover, rgba(255, 255, 255, 0.08));
  color: var(--shell-text-primary, #f1f5f9);
}

.presenter-console__font-btn:disabled {
  opacity: 0.35;
  cursor: not-allowed;
}

.presenter-console__font-value {
  min-width: 36px;
  text-align: center;
  font-size: 11px;
  font-variant-numeric: tabular-nums;
  color: var(--shell-text-muted, #94a3b8);
}

.presenter-console__notes {
  flex: 1;
  min-height: 0;
  margin-top: 0.625rem;
  padding-right: 0.25rem;
  overflow: auto;
  white-space: pre-wrap;
  color: var(--shell-notes-text, #e2e8f0);
  line-height: 1.65;
}

.presenter-console__next {
  min-height: 0;
}

.presenter-console__next-frame {
  display: block;
  flex: 1;
  width: 100%;
  max-width: 100%;
  min-height: 0;
  margin-top: 0.5rem;
  overflow: hidden;
  border: 1px solid var(--shell-border, rgba(255, 255, 255, 0.09));
  border-radius: var(--shell-radius-md, 10px);
  background: var(--shell-bg-stage, #11141b);
  cursor: pointer;
  transition: border-color 150ms ease;
}

.presenter-console__next-frame:hover {
  border-color: var(--shell-accent-border, rgba(129, 140, 248, 0.5));
}

.presenter-console__empty,
.presenter-console__fallback {
  display: flex;
  align-items: center;
  justify-content: center;
  flex: 1;
  height: 100%;
  color: var(--shell-text-muted, #94a3b8);
  font-size: 0.875rem;
}

.presenter-console__dock {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 0.75rem;
  padding: 0.625rem 1rem;
  border-top: 1px solid var(--shell-border, rgba(255, 255, 255, 0.09));
  background: var(--shell-surface, #161b26);
}

.presenter-console__dock-playback {
  flex: 1 1 360px;
}

.presenter-console__dock-timer {
  flex: 0 1 auto;
}

.presenter-console__button {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 0.375rem;
  height: var(--shell-control-md, 32px);
  padding: 0 0.75rem;
  border: 1px solid var(--shell-border-strong, rgba(255, 255, 255, 0.16));
  border-radius: var(--shell-radius-md, 10px);
  background: var(--shell-surface-elevated, #1c2333);
  color: var(--shell-text-secondary, #cbd5e1);
  font-size: 0.75rem;
  font-weight: 600;
  cursor: pointer;
  transition: background-color 150ms ease, border-color 150ms ease, color 150ms ease;
}

.presenter-console__button:hover {
  background: var(--shell-surface-hover, rgba(255, 255, 255, 0.08));
  color: var(--shell-text-primary, #f1f5f9);
}

.presenter-console__button:focus-visible,
.presenter-console__seg-btn:focus-visible,
.presenter-console__font-btn:focus-visible {
  outline: 2px solid var(--shell-accent-text, #a5b4fc);
  outline-offset: 2px;
}

.presenter-console__display-status {
  display: inline-flex;
  align-items: center;
  gap: 0.375rem;
  height: var(--shell-control-md, 32px);
  border: 1px solid var(--shell-border, rgba(255, 255, 255, 0.09));
  border-radius: var(--shell-radius-md, 10px);
  background: var(--shell-surface-elevated, #1c2333);
  padding: 0 0.625rem;
  color: var(--shell-text-muted, #94a3b8);
  font-size: 0.75rem;
  font-weight: 600;
  white-space: nowrap;
}

.presenter-console__status-dot {
  width: 6px;
  height: 6px;
  border-radius: 9999px;
  background: currentColor;
}

.presenter-console__display-status--ok {
  border-color: var(--shell-success-border, rgba(52, 211, 153, 0.38));
  background: var(--shell-success-soft, rgba(16, 185, 129, 0.16));
  color: var(--shell-success, #34d399);
}

.presenter-console__display-status--fullscreen {
  border-color: var(--shell-accent-border, rgba(129, 140, 248, 0.5));
  background: var(--shell-accent-soft, rgba(99, 102, 241, 0.18));
  color: var(--shell-accent-text, #a5b4fc);
}

.presenter-console__display-status--closed {
  border-color: var(--shell-danger-border, rgba(248, 113, 113, 0.42));
  background: var(--shell-danger-soft, rgba(239, 68, 68, 0.16));
  color: var(--shell-danger, #f87171);
}

.presenter-console__button--danger {
  border-color: var(--shell-danger-border, rgba(248, 113, 113, 0.42));
  background: var(--shell-danger-soft, rgba(239, 68, 68, 0.16));
  color: var(--shell-danger, #f87171);
}

.presenter-console__button--danger:hover {
  background: var(--shell-danger-hover, rgba(239, 68, 68, 0.24));
  color: var(--shell-danger-hover-text, #fecaca);
}

.presenter-console__warning {
  position: fixed;
  right: 1rem;
  bottom: 4.75rem;
  z-index: var(--shell-z-toast, 500);
  max-width: min(420px, calc(100vw - 2rem));
  border: 1px solid var(--shell-warning-border, rgba(251, 191, 36, 0.38));
  border-radius: var(--shell-radius-md, 10px);
  background: var(--shell-surface-glass-strong, rgba(16, 20, 29, 0.92));
  padding: 0.625rem 0.875rem;
  color: var(--shell-warning, #fbbf24);
  font-size: 0.8125rem;
  box-shadow: var(--shell-shadow-float, 0 14px 36px rgba(0, 0, 0, 0.45));
  backdrop-filter: blur(12px);
}

@media (max-width: 960px) {
  .presenter-console__focus {
    grid-template-columns: 1fr;
    grid-template-rows: minmax(200px, 1fr) minmax(200px, 1fr);
  }
}
</style>
