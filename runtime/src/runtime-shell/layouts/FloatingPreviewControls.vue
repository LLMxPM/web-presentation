<!--
  文件用途：窗口预览与分享页的轻量化底部浮动控制坞，统一承载翻页、页码、卡片总览、演讲模式、导出、快捷键与全屏放映入口。
-->

<template>
  <div
    class="floating-hud"
    :style="{ bottom: `${bottomOffsetPx}px`, left: `calc(50% + ${horizontalOffsetPx}px)` }"
    data-testid="floating-preview-controls"
    role="toolbar"
    aria-label="预览控制"
  >
    <!-- 翻页与页码锚点 -->
    <div class="floating-hud__group">
      <button
        type="button"
        class="nav-button nav-button--previous"
        :class="{ 'nav-button--disabled': !canGoPrevious }"
        :aria-disabled="!canGoPrevious"
        :title="canGoPrevious ? `上一页 ${previousTitle}` : '当前已经是首页'"
        aria-label="上一页"
        @click.stop="emit('previous')"
      >
        <ChevronLeft :size="16" />
      </button>

      <button
        v-if="cardModeAvailable"
        type="button"
        class="floating-hud__page-pill floating-hud__page-pill--interactive"
        data-testid="preview-page-indicator"
        title="打开卡片模式 (O)"
        aria-label="打开卡片模式"
        @click.stop="emit('open-card-mode')"
      >
        <span>{{ currentPage }}</span>
        <span class="floating-hud__page-sep">/</span>
        <span>{{ totalPages }}</span>
      </button>
      <span
        v-else
        class="floating-hud__page-pill"
        data-testid="preview-page-indicator"
      >
        <span>{{ currentPage }}</span>
        <span class="floating-hud__page-sep">/</span>
        <span>{{ totalPages }}</span>
      </span>

      <button
        type="button"
        class="nav-button nav-button--next"
        :class="{ 'nav-button--disabled': !canGoNext }"
        :aria-disabled="!canGoNext"
        :title="canGoNext ? `下一页 ${nextTitle}` : '当前已经是末页'"
        aria-label="下一页"
        @click.stop="emit('next')"
      >
        <ChevronRight :size="16" />
      </button>
    </div>

    <span class="floating-hud__divider" aria-hidden="true"></span>

    <!-- 辅助工具区 -->
    <div class="floating-hud__group">
      <button
        v-if="cardModeAvailable"
        type="button"
        class="nav-button nav-button--cards"
        title="卡片模式 (O)"
        aria-label="卡片模式"
        @click.stop="emit('open-card-mode')"
      >
        <LayoutGrid :size="15" />
      </button>

      <button
        v-if="presenterAvailable"
        type="button"
        class="nav-button nav-button--presenter"
        title="演讲模式 (Shift+P)"
        aria-label="演讲模式"
        @click.stop="emit('open-presenter')"
      >
        <Monitor :size="15" />
      </button>

      <button
        v-if="exportAvailable"
        type="button"
        class="nav-button nav-button--export"
        title="导出"
        aria-label="导出"
        :aria-busy="exportLoading"
        @click.stop="emit('open-export')"
      >
        <FileDown :size="15" />
      </button>

      <button
        type="button"
        class="nav-button nav-button--shortcuts"
        data-testid="preview-shortcuts-button"
        title="快捷键 (?)"
        aria-label="快捷键"
        @click.stop="emit('toggle-shortcuts')"
      >
        <Keyboard :size="15" />
      </button>

      <button
        type="button"
        class="nav-button nav-button--theme"
        data-testid="shell-theme-toggle"
        :title="shellThemeTitle"
        :aria-label="shellThemeLabel"
        @click.stop="cycleShellTheme"
      >
        <Sun v-if="preference === 'light'" :size="15" />
        <Moon v-else-if="preference === 'dark'" :size="15" />
        <SunMoon v-else :size="15" />
      </button>
    </div>

    <span class="floating-hud__divider" aria-hidden="true"></span>

    <!-- 主放映动作 -->
    <button
      type="button"
      class="fullscreen-button"
      title="进入放映"
      aria-label="进入放映"
      @click.stop="emit('enter-slideshow')"
    >
      <Maximize2 :size="14" />
      <span class="floating-hud__primary-label">放映</span>
    </button>
  </div>
</template>

<script setup lang="ts">
import {
  ChevronLeft,
  ChevronRight,
  FileDown,
  Keyboard,
  LayoutGrid,
  Maximize2,
  Monitor,
  Moon,
  Sun,
  SunMoon,
} from '@lucide/vue'
import { useShellTheme } from '@/core/composables/useShellTheme'

const { preference, shellThemeLabel, shellThemeTitle, cycleShellTheme } = useShellTheme()

interface Props {
  /** 当前页码（1 起；无页面时为 0）。 */
  currentPage: number
  /** 总页数。 */
  totalPages: number
  /** 是否可翻到上一页。 */
  canGoPrevious: boolean
  /** 是否可翻到下一页。 */
  canGoNext: boolean
  /** 上一页标题（用于 hover 提示）。 */
  previousTitle: string
  /** 下一页标题（用于 hover 提示）。 */
  nextTitle: string
  /** 是否允许打开卡片模式。 */
  cardModeAvailable: boolean
  /** 是否允许进入演讲模式。 */
  presenterAvailable: boolean
  /** 是否允许打开导出弹窗。 */
  exportAvailable: boolean
  /** 导出弹窗是否处于首次加载中。 */
  exportLoading: boolean
  /** 距底部的避让偏移像素。 */
  bottomOffsetPx?: number
  /** 补偿侧边导航栏宽度的水平居中偏移像素。 */
  horizontalOffsetPx?: number
}

withDefaults(defineProps<Props>(), {
  bottomOffsetPx: 14,
  horizontalOffsetPx: 0,
})

const emit = defineEmits<{
  previous: []
  next: []
  'open-card-mode': []
  'open-presenter': []
  'open-export': []
  'toggle-shortcuts': []
  'enter-slideshow': []
}>()
</script>

<style scoped>
.floating-hud {
  position: fixed;
  left: 50%;
  transform: translateX(-50%);
  z-index: var(--shell-z-hud, 120);
  display: flex;
  align-items: center;
  gap: 4px;
  max-width: calc(100vw - 24px);
  padding: 4px 6px;
  border-radius: var(--shell-radius-pill, 9999px);
  border: 1px solid var(--shell-border, rgba(255, 255, 255, 0.09));
  background: var(--shell-surface-glass, rgba(16, 20, 29, 0.82));
  color: var(--shell-text-primary, #f1f5f9);
  box-shadow: var(--shell-shadow-float, 0 14px 36px rgba(0, 0, 0, 0.45));
  backdrop-filter: blur(18px) saturate(1.2);
  opacity: 1;
  transition:
    left 220ms cubic-bezier(0.4, 0, 0.2, 1),
    bottom 220ms ease,
    border-color 180ms ease,
    background-color 180ms ease;
}

.floating-hud:hover,
.floating-hud:focus-within {
  background: var(--shell-surface-glass-strong, rgba(16, 20, 29, 0.92));
  border-color: var(--shell-border-strong, rgba(255, 255, 255, 0.16));
}

.floating-hud__group {
  display: flex;
  align-items: center;
  gap: 2px;
}

.floating-hud__divider {
  width: 1px;
  height: 16px;
  background: var(--shell-border, rgba(255, 255, 255, 0.09));
  flex-shrink: 0;
}

.floating-hud__page-pill {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 3px;
  min-width: 52px;
  height: var(--shell-control-sm, 28px);
  padding: 0 8px;
  border: 0;
  border-radius: var(--shell-radius-pill, 9999px);
  background: transparent;
  color: var(--shell-text-secondary, #cbd5e1);
  font-size: 12px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}

.floating-hud__page-pill--interactive {
  cursor: pointer;
  transition: background-color 150ms ease, color 150ms ease;
}

.floating-hud__page-pill--interactive:hover {
  background: var(--shell-surface-hover, rgba(255, 255, 255, 0.08));
  color: var(--shell-text-primary, #f1f5f9);
}

.floating-hud__page-sep {
  color: var(--shell-text-subtle, #64748b);
}

.nav-button {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: var(--shell-control-md, 32px);
  height: var(--shell-control-md, 32px);
  border: 1px solid transparent;
  border-radius: var(--shell-radius-pill, 9999px);
  background: transparent;
  color: var(--shell-text-secondary, #cbd5e1);
  cursor: pointer;
  transition: background-color 150ms ease, color 150ms ease;
}

.nav-button:hover:not(.nav-button--disabled) {
  background: var(--shell-surface-hover, rgba(255, 255, 255, 0.08));
  color: var(--shell-text-primary, #f1f5f9);
}

.nav-button:focus-visible,
.floating-hud__page-pill--interactive:focus-visible,
.fullscreen-button:focus-visible {
  outline: 2px solid var(--shell-accent-text, #a5b4fc);
  outline-offset: 2px;
}

.nav-button--disabled {
  opacity: 0.32;
  cursor: not-allowed;
}

.fullscreen-button {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 5px;
  height: var(--shell-control-md, 32px);
  padding: 0 13px;
  border: 1px solid transparent;
  border-radius: var(--shell-radius-pill, 9999px);
  background: var(--shell-accent, #6366f1);
  color: #ffffff;
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
  white-space: nowrap;
  box-shadow: var(--shell-shadow-accent, 0 2px 10px rgba(99, 102, 241, 0.36));
  transition: background-color 150ms ease, box-shadow 150ms ease;
}

.fullscreen-button:hover {
  background: var(--shell-accent-hover, #4f46e5);
}

@media (max-width: 640px) {
  .floating-hud {
    gap: 4px;
    padding: 4px 6px;
  }

  .floating-hud__primary-label {
    display: none;
  }

  .fullscreen-button {
    width: var(--shell-control-md, 32px);
    padding: 0;
  }
}
</style>
