<!--
  文件用途：复用演讲者模式平铺布局，供演讲者控制台和卡片模式展示页面卡片。
-->

<template>
  <section ref="grid" class="presenter-console__grid" :style="gridStyles">
    <button
      v-for="page in pages"
      :key="page.path"
      class="presenter-console__tile"
      :class="{ 'presenter-console__tile--active': page.path === currentPath }"
      type="button"
      @click="handleNavigate(page.path)"
    >
      <div class="presenter-console__tile-preview" :style="previewStyle">
        <div class="presenter-console__preview-shell">
          <div class="presenter-console__preview-content" inert aria-hidden="true">
            <ViewPreview :file-path="page.componentPath" />
          </div>
          <div class="presenter-console__preview-shield" aria-hidden="true"></div>
        </div>
      </div>
      <div class="presenter-console__tile-caption">
        <span>{{ page.pageNumber }}</span>
        <strong>{{ page.title }}</strong>
      </div>
    </button>
  </section>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'

import ViewPreview from '@/runtime-shell/preview/ViewPreview.vue'
import type { PresenterPage } from '@/runtime-shell/presenter/usePresenterController'
import { appPageConfig, DEFAULT_PAGE_CONFIG } from '@/core/utils/config'

interface Props {
  pages: PresenterPage[]
  currentPath: string
  tileSize: number
}

const props = defineProps<Props>()

const emit = defineEmits<{
  navigate: [path: string]
}>()

const grid = ref<HTMLElement>()

/**
 * 滚动激活卡片到可见区域，仅调整网格自身滚动位置，避免触发全局 scrollIntoView 导致页面抖动。
 */
function scrollToActiveTile(): void {
  const container = grid.value
  if (!container) return
  const activeTile = container.querySelector<HTMLElement>('.presenter-console__tile--active')
  if (!activeTile) return

  const containerRect = container.getBoundingClientRect()
  const tileRect = activeTile.getBoundingClientRect()

  // 若已经在网格的可视范围内，不进行多余滚动，避免画面抖动
  if (tileRect.top >= containerRect.top && tileRect.bottom <= containerRect.bottom) {
    return
  }

  if (tileRect.top < containerRect.top) {
    container.scrollTop -= (containerRect.top - tileRect.top + 8)
  } else if (tileRect.bottom > containerRect.bottom) {
    container.scrollTop += (tileRect.bottom - containerRect.bottom + 8)
  }
}

// 选页仅滚动当前卡片，不改变展示模式。
watch(() => props.currentPath, () => {
  requestAnimationFrame(() => {
    scrollToActiveTile()
  })
}, { immediate: true })

const gridStyles = computed(() => ({
  gridTemplateColumns: `repeat(auto-fill, minmax(${props.tileSize}px, 1fr))`,
  alignContent: 'start',
  gridAutoRows: 'max-content',
}))

/**
 * 动态匹配当前项目页面画布比例，避免硬编码 16:9 导致非宽屏项目缩略图高度失真。
 */
const previewStyle = computed(() => {
  const width = appPageConfig.value?.width || DEFAULT_PAGE_CONFIG.width
  const height = appPageConfig.value?.height || DEFAULT_PAGE_CONFIG.height
  return {
    aspectRatio: `${width} / ${height}`,
  }
})

/**
 * 处理页面卡片点击，交由使用方决定导航方式。
 * @param path 页面路由路径
 */
function handleNavigate(path: string): void {
  emit('navigate', path)
}
</script>

<style>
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

.presenter-console__grid {
  display: grid;
  gap: 1rem;
  align-items: start;
  align-content: start;
  grid-auto-rows: max-content;
  flex: 1;
  min-height: 0;
  height: 100%;
  max-height: 100%;
  overflow-y: auto;
  overflow-x: hidden;
  padding: 0.25rem;
}

.presenter-console__tile {
  display: flex;
  min-width: 0;
  flex-direction: column;
  overflow: hidden;
  border: 1px solid var(--shell-border, rgba(255, 255, 255, 0.09));
  border-radius: var(--shell-radius-md, 10px);
  background: var(--shell-surface, #161b26);
  text-align: left;
  box-shadow: var(--shell-shadow-thumb, 0 10px 24px rgba(0, 0, 0, 0.32));
  cursor: pointer;
  height: max-content;
  transition: border-color 150ms ease, box-shadow 150ms ease, background-color 150ms ease;
}

.presenter-console__tile:hover {
  border-color: var(--shell-border-strong, rgba(255, 255, 255, 0.16));
  background: var(--shell-surface-elevated, #1c2333);
  box-shadow: var(--shell-shadow-thumb-hover, 0 8px 18px rgba(0, 0, 0, 0.42));
}

.presenter-console__tile--active {
  border-color: var(--shell-accent, #6366f1);
  box-shadow: var(--shell-shadow-thumb-active, 0 0 0 2px var(--shell-accent, #6366f1), 0 6px 16px rgba(99, 102, 241, 0.28));
}

.presenter-console__tile-preview {
  aspect-ratio: 16 / 9;
  overflow: hidden;
  background: var(--shell-bg-stage, #11141b);
  border-bottom: 1px solid var(--shell-border, rgba(255, 255, 255, 0.09));
}

.presenter-console__tile-caption {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  min-width: 0;
  padding: 0.625rem 0.75rem;
  color: var(--shell-text-secondary, #cbd5e1);
  font-size: 0.75rem;
  line-height: 1.25;
}

.presenter-console__tile-caption span {
  flex-shrink: 0;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 1.25rem;
  height: 1.25rem;
  padding: 0 0.375rem;
  border-radius: 0.375rem;
  background: var(--shell-control-bg, rgba(255, 255, 255, 0.08));
  color: var(--shell-text-muted, #94a3b8);
  font-size: 0.6875rem;
  font-weight: 700;
  font-variant-numeric: tabular-nums;
  line-height: 1;
}

.presenter-console__tile--active .presenter-console__tile-caption span {
  background: var(--shell-accent, #6366f1);
  color: #ffffff;
}

.presenter-console__tile-caption strong {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-weight: 600;
  color: var(--shell-text-primary, #f1f5f9);
  line-height: 1.25;
}
</style>
