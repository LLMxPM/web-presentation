<!--
  文件用途：提供紧凑的暗色底部缩略图导航条，支持整条底栏收起、横向分组标签和分组折叠。
-->

<template>
  <div class="bottom-strip" :class="{ 'bottom-strip--collapsed': collapsed }">
    <div class="bottom-strip__bar" :class="{ 'bottom-strip__bar--collapsed': collapsed }">
      <span
        v-if="!collapsed && appTitle"
        class="bottom-strip__brand"
        :title="appTitle"
      >
        <AppBrandIcon v-if="appIcon" :name="appIcon" :alt="appTitle" :size="18" class="shrink-0" />
        <span class="min-w-0 truncate">{{ appTitle }}</span>
      </span>

      <button
        type="button"
        class="bottom-strip__collapse-btn"
        :title="collapsed ? '展开底栏' : '收起底栏'"
        :aria-label="collapsed ? '展开底栏' : '收起底栏'"
        @click="toggleStripCollapsed"
      >
        <ChevronDown
          :size="15"
          class="transition-transform duration-200"
          :class="{ 'rotate-180': !collapsed }"
        />
        <span v-if="collapsed" class="text-[11px] font-medium">缩略图</span>
      </button>

      <!-- 缩略图栏视图操作：切到侧边缩略图、打开卡片模式 -->
      <div
        v-if="!collapsed && (modeToggleAvailable || cardModeAvailable)"
        class="bottom-strip__actions"
      >
        <button
          v-if="modeToggleAvailable"
          type="button"
          class="bottom-strip__action-btn"
          title="切换到侧边缩略图"
          aria-label="切换到侧边缩略图"
          data-testid="bottom-preview-switch-mode"
          @click.stop="requestMenuModeToggle"
        >
          <PanelLeft :size="14" />
          <span class="hidden sm:inline">侧边缩略图</span>
        </button>
        <button
          v-if="cardModeAvailable"
          type="button"
          class="bottom-strip__action-btn"
          title="卡片模式"
          aria-label="卡片模式"
          data-testid="bottom-preview-card-mode"
          @click.stop="requestCardMode"
        >
          <LayoutGrid :size="14" />
          <span class="hidden sm:inline">卡片模式</span>
        </button>
      </div>
    </div>

    <div v-if="!collapsed" class="flex-1 min-h-0 relative flex items-center w-full">
      <transition name="fade">
        <button
          v-if="canScrollLeft"
          type="button"
          class="bottom-strip__scroll-btn left-0 -translate-x-2 z-30"
          aria-label="向左滚动缩略图"
          @click.stop.prevent="scrollBy(-300)"
        >
          <ChevronLeft :size="16" />
        </button>
      </transition>

      <div
        ref="scrollContainer"
        class="flex-1 h-full flex items-stretch gap-2.5 overflow-x-auto overflow-y-hidden scrollbar-none px-2 py-1"
        :class="hasHorizontalOverflow ? 'justify-start' : 'justify-center'"
        @scroll="handleScroll"
      >
        <template v-for="section in previewSections" :key="section.id">
          <section
            v-if="section.kind === 'group'"
            class="bottom-strip__group"
            :class="{
              'bottom-strip__group--active': section.items.some(isActiveRoute),
              'bottom-strip__group--collapsed': isGroupCollapsed(section.id),
            }"
          >
            <button
              type="button"
              class="bottom-strip__group-header"
              :title="isGroupCollapsed(section.id) ? `展开分组 ${section.title}` : `折叠分组 ${section.title}`"
              @click="toggleGroupCollapse(section.id)"
            >
              <span class="truncate">{{ section.title }}</span>
              <ChevronRight
                :size="12"
                class="shrink-0 transition-transform duration-200"
                :class="isGroupCollapsed(section.id) ? '' : 'rotate-90'"
              />
            </button>

            <div v-if="!isGroupCollapsed(section.id)" class="flex-1 min-h-0 flex items-stretch gap-2">
              <PreviewThumbnail
                v-for="item in section.items"
                :key="item.path"
                :item="item"
                :active="isActiveRoute(item)"
                :page-config="resolvedPageConfig"
                :page-number="resolvePageNumber(item)"
                fill-height
                class="flex-none h-full"
              />
            </div>
          </section>

          <PreviewThumbnail
            v-else
            :item="section.item"
            :active="isActiveRoute(section.item)"
            :page-config="resolvedPageConfig"
            :page-number="resolvePageNumber(section.item)"
            fill-height
            class="flex-none h-full"
          />
        </template>
      </div>

      <transition name="fade">
        <button
          v-if="canScrollRight"
          type="button"
          class="bottom-strip__scroll-btn right-0 translate-x-2 z-30"
          aria-label="向右滚动缩略图"
          @click.stop.prevent="scrollBy(300)"
        >
          <ChevronRight :size="16" />
        </button>
      </transition>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, ref, onMounted, onUnmounted, nextTick, watch } from 'vue'
import { ChevronDown, ChevronLeft, ChevronRight, LayoutGrid, PanelLeft } from '@lucide/vue'
import { useRoute } from 'vue-router'

import PreviewThumbnail from '@/runtime-shell/layouts/PreviewThumbnail.vue'
import AppBrandIcon from '@/runtime-shell/layouts/AppBrandIcon.vue'
import type { MenuItem } from '@/core/types/menu'
import { DEFAULT_PAGE_CONFIG } from '@/core/utils/config'
import { createRafResizeObserver } from '@/core/utils/resize-observer'
import { isRouteActive } from '@/core/utils/route-generator'

interface GroupSection {
  kind: 'group'
  id: string
  title: string
  items: MenuItem[]
}

interface ItemSection {
  kind: 'item'
  id: string
  item: MenuItem
}

type PreviewSection = GroupSection | ItemSection

interface Props {
  navigationItems: MenuItem[]
  pageConfig?: {
    width?: number
    height?: number
  }
  appConfig?: {
    icon?: string
    title?: string
  }
  collapsed?: boolean
  /** 是否允许切换到侧边缩略图。 */
  modeToggleAvailable?: boolean
  /** 是否显示卡片模式入口。 */
  cardModeAvailable?: boolean
}

const props = withDefaults(defineProps<Props>(), {
  pageConfig: () => ({}),
  appConfig: () => ({}),
  collapsed: false,
  modeToggleAvailable: false,
  cardModeAvailable: false,
})

const emit = defineEmits<{
  (e: 'collapsed-change', collapsed: boolean): void
  (e: 'toggle-menu-mode'): void
  (e: 'open-card-mode'): void
}>()

const route = useRoute()
const collapsedGroupIds = ref<Set<string>>(new Set())

// 滚动相关
const scrollContainer = ref<HTMLElement | null>(null)
const canScrollLeft = ref(false)
const canScrollRight = ref(false)
const hasHorizontalOverflow = ref(false)
let resizeObserver: ResizeObserver | null = null

const checkScroll = () => {
  if (!scrollContainer.value) return
  const { scrollLeft, scrollWidth, clientWidth } = scrollContainer.value
  hasHorizontalOverflow.value = scrollWidth > clientWidth + 1
  canScrollLeft.value = scrollLeft > 0
  canScrollRight.value = hasHorizontalOverflow.value && Math.ceil(scrollLeft + clientWidth) < scrollWidth
}

const handleScroll = () => {
  checkScroll()
}

const scrollBy = (offset: number) => {
  if (scrollContainer.value) {
    scrollContainer.value.scrollBy({ left: offset, behavior: 'smooth' })
  }
}

/**
 * 将当前激活缩略图滚动到可视区域中部。
 * @param behavior 滚动动画方式，路由切换使用 smooth，初始同步使用 auto
 */
const scrollActiveThumbnailIntoView = (behavior: ScrollBehavior): void => {
  if (!scrollContainer.value || props.collapsed) return

  const thumbnailElements = Array.from(
    scrollContainer.value.querySelectorAll<HTMLElement>('[data-preview-thumbnail-path]'),
  )
  const activeElement = thumbnailElements.find((element) => {
    const thumbnailPath = element.dataset.previewThumbnailPath
    return typeof thumbnailPath === 'string' && isRouteActive(thumbnailPath, route.path)
  })

  activeElement?.scrollIntoView({
    behavior,
    block: 'nearest',
    inline: 'center',
  })
}

/**
 * 等待 DOM 更新后同步滚动状态和当前缩略图位置。
 * @param behavior 当前缩略图居中使用的滚动动画方式
 */
const syncScrollState = (behavior: ScrollBehavior): void => {
  void nextTick(() => {
    checkScroll()
    scrollActiveThumbnailIntoView(behavior)
  })
}

onMounted(() => {
  if (scrollContainer.value) {
    resizeObserver = createRafResizeObserver(() => {
      checkScroll()
    })
    resizeObserver.observe(scrollContainer.value)
    syncScrollState('auto')
  }
})

onUnmounted(() => {
  if (resizeObserver && scrollContainer.value) {
    resizeObserver.unobserve(scrollContainer.value)
  }
})

watch(() => props.collapsed, (collapsed) => {
  if (collapsed) {
    void nextTick(checkScroll)
    return
  }
  syncScrollState('auto')
}, { flush: 'post' })

watch(() => props.navigationItems, () => {
  syncScrollState('auto')
}, { deep: true, flush: 'post' })

watch(() => route.path, () => {
  syncScrollState('smooth')
}, { flush: 'post' })

/**
 * 归一化底部缩略图分段。
 * @returns 有子页的目录渲染为分组；无子页的顶层页面直接渲染为独立缩略图
 */
const previewSections = computed<PreviewSection[]>(() => {
  return props.navigationItems.map((item) => {
    if (item.children && item.children.length > 0) {
      return {
        kind: 'group',
        id: item.id || item.path,
        title: item.title,
        items: item.children,
      } satisfies GroupSection
    }

    return {
      kind: 'item',
      id: item.id || item.path,
      item,
    } satisfies ItemSection
  })
})

/** 按展开顺序计算所有页面页码。 */
const leafPageNumberMap = computed(() => {
  const map = new Map<string, number>()
  let counter = 1
  for (const item of props.navigationItems) {
    if (item.children && item.children.length > 0) {
      for (const child of item.children) {
        const metaNumber = typeof child.meta?.pageNumber === 'number' ? child.meta.pageNumber : counter
        map.set(child.path, metaNumber)
        counter += 1
      }
    } else {
      const metaNumber = typeof item.meta?.pageNumber === 'number' ? item.meta.pageNumber : counter
      map.set(item.path, metaNumber)
      counter += 1
    }
  }
  return map
})

/** 解析页面页码。 */
const resolvePageNumber = (item: MenuItem): number | undefined => {
  return leafPageNumberMap.value.get(item.path)
}

/** 底栏中展示的应用标题。 */
const appTitle = computed(() => props.appConfig?.title?.trim() || '')

/** 底栏标题旁展示的项目图标名称。 */
const appIcon = computed(() => props.appConfig?.icon?.trim() || '')

/** 当前缩略图使用的画布尺寸。 */
const resolvedPageConfig = computed(() => {
  const width = Number(props.pageConfig?.width)
  const height = Number(props.pageConfig?.height)

  return {
    width: Number.isFinite(width) && width > 0 ? width : DEFAULT_PAGE_CONFIG.width,
    height: Number.isFinite(height) && height > 0 ? height : DEFAULT_PAGE_CONFIG.height,
  }
})

/** 判断指定分组是否已折叠。 */
const isGroupCollapsed = (groupId: string): boolean => {
  return collapsedGroupIds.value.has(groupId)
}

/** 切换整条底栏的展开状态。 */
const toggleStripCollapsed = (): void => {
  emit('collapsed-change', !props.collapsed)
}

/** 请求切换到侧边缩略图模式。 */
const requestMenuModeToggle = (): void => {
  emit('toggle-menu-mode')
}

/** 请求打开卡片模式。 */
const requestCardMode = (): void => {
  emit('open-card-mode')
}

/** 切换分组折叠状态。 */
const toggleGroupCollapse = (groupId: string): void => {
  if (collapsedGroupIds.value.has(groupId)) {
    collapsedGroupIds.value.delete(groupId)
  } else {
    collapsedGroupIds.value.add(groupId)
  }
  syncScrollState('auto')
}

/** 判断目标项是否与当前路由匹配。 */
const isActiveRoute = (item: MenuItem): boolean => {
  return isRouteActive(item.path, route.path)
}
</script>

<style scoped>
.bottom-strip {
  height: 100%;
  display: flex;
  flex-direction: column;
  gap: 6px;
  min-height: 0;
  position: relative;
}

.bottom-strip--collapsed {
  justify-content: center;
  align-items: center;
}

.bottom-strip__bar {
  position: relative;
  height: 28px;
  width: 100%;
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  padding: 0 12px;
}

.bottom-strip__bar--collapsed {
  padding: 0;
}

.bottom-strip__brand {
  position: absolute;
  left: 6px;
  display: flex;
  align-items: center;
  gap: 6px;
  max-width: calc(50% - 4.5rem);
  overflow: hidden;
  font-size: 13px;
  font-weight: 600;
  color: var(--shell-text-secondary, #cbd5e1);
}

.bottom-strip__collapse-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 4px;
  min-width: 44px;
  height: 24px;
  padding: 0 10px;
  border: 1px solid var(--shell-border, rgba(255, 255, 255, 0.09));
  border-radius: var(--shell-radius-pill, 9999px);
  background: var(--shell-surface-elevated, #1c2333);
  color: var(--shell-text-muted, #94a3b8);
  cursor: pointer;
  z-index: 10;
  transition: background-color 150ms ease, color 150ms ease, border-color 150ms ease;
}

.bottom-strip__collapse-btn:hover {
  background: var(--shell-surface-hover, rgba(255, 255, 255, 0.08));
  border-color: var(--shell-border-strong, rgba(255, 255, 255, 0.16));
  color: var(--shell-text-primary, #f1f5f9);
}

.bottom-strip__actions {
  position: absolute;
  right: 4px;
  top: 50%;
  transform: translateY(-50%);
  display: flex;
  align-items: center;
  gap: 4px;
}

.bottom-strip__action-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 5px;
  height: 26px;
  padding: 0 9px;
  border: 1px solid var(--shell-border, rgba(255, 255, 255, 0.09));
  border-radius: var(--shell-radius-pill, 9999px);
  background: var(--shell-surface-elevated, #1c2333);
  color: var(--shell-text-secondary, #cbd5e1);
  font-size: 12px;
  font-weight: 500;
  cursor: pointer;
  transition: background-color 150ms ease, border-color 150ms ease, color 150ms ease;
}

.bottom-strip__action-btn:hover {
  background: var(--shell-surface-hover, rgba(255, 255, 255, 0.08));
  border-color: var(--shell-border-strong, rgba(255, 255, 255, 0.16));
  color: var(--shell-text-primary, #f1f5f9);
}

.bottom-strip__scroll-btn {
  position: absolute;
  top: 50%;
  transform: translateY(-50%);
  width: 28px;
  height: 28px;
  display: flex;
  align-items: center;
  justify-content: center;
  border-radius: var(--shell-radius-pill, 9999px);
  border: 1px solid var(--shell-border-strong, rgba(255, 255, 255, 0.16));
  background: var(--shell-surface-glass-strong, rgba(16, 20, 29, 0.92));
  color: var(--shell-text-primary, #f1f5f9);
  box-shadow: var(--shell-shadow-float, 0 14px 36px rgba(0, 0, 0, 0.45));
  backdrop-filter: blur(10px);
  cursor: pointer;
  transition: background-color 150ms ease;
}

.bottom-strip__scroll-btn:hover {
  background: var(--shell-surface-elevated, #1c2333);
}

.bottom-strip__group {
  flex: none;
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding: 4px 6px 6px;
  border-radius: var(--shell-radius-md, 10px);
  border: 1px solid var(--shell-border, rgba(255, 255, 255, 0.09));
  background: var(--shell-surface-subtle, rgba(16, 20, 29, 0.6));
}

.bottom-strip__group--active {
  border-color: var(--shell-accent-border, rgba(129, 140, 248, 0.5));
  background: rgba(99, 102, 241, 0.08);
}

.bottom-strip__group--collapsed {
  justify-content: center;
}

.bottom-strip__group-header {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  max-width: 160px;
  padding: 0 4px;
  border: 0;
  background: transparent;
  color: var(--shell-text-muted, #94a3b8);
  font-size: 11px;
  font-weight: 600;
  line-height: 1.2;
  cursor: pointer;
  flex-shrink: 0;
}

.bottom-strip__group--active .bottom-strip__group-header {
  color: var(--shell-accent-text, #a5b4fc);
}

.bottom-strip__group-header:hover {
  color: var(--shell-text-primary, #f1f5f9);
}

/* 隐藏原生滚动条 */
.scrollbar-none::-webkit-scrollbar {
  display: none;
}

.scrollbar-none {
  -ms-overflow-style: none;
  scrollbar-width: none;
}

/* 渐隐动画 */
.fade-enter-active,
.fade-leave-active {
  transition: opacity 0.2s ease;
}

.fade-enter-from,
.fade-leave-to {
  opacity: 0;
}
</style>
