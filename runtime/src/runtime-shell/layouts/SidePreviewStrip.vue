<!-- 文件用途：响应式暗色侧边预览导航栏，负责应用标题与带页码、标题的缩略图预览。 -->
<template>
  <div class="side-strip-container">
    <aside
      class="side-strip-aside"
      :class="isCollapsed ? 'w-16' : 'w-[260px]'"
    >
      <SidebarShellHeader
        :title="appConfig.title"
        :icon="appConfig.icon"
        :collapsed="isCollapsed"
        @toggle-collapse="toggleCollapse"
      />

      <nav class="flex-1 overflow-hidden">
        <div
          class="h-full overflow-y-auto overflow-x-hidden px-2.5 py-2.5 side-strip-scroll"
          :class="isCollapsed ? 'scrollbar-none' : ''"
        >
          <ul class="list-none m-0 p-0 space-y-2.5">
            <li v-for="item in navigationItems" :key="item.path">
              <div
                v-if="item.children && item.children.length > 0"
                class="side-strip-group"
                :class="{
                  'side-strip-group--collapsed': isCollapsed,
                  'side-strip-group--expanded': !isCollapsed && isMenuExpanded(item.path),
                  'side-strip-group--active': hasActiveChildRoute(item),
                }"
              >
                <div
                  class="relative"
                  @mouseenter="isCollapsed ? showSimpleTooltip(item.title, $event) : null"
                  @mouseleave="isCollapsed ? hideSimpleTooltip() : null"
                >
                  <button
                    type="button"
                    class="side-strip-group__header w-full"
                    :class="[
                      isCollapsed ? 'side-strip-group__header--collapsed' : '',
                      hasActiveChildRoute(item) ? 'side-strip-group__header--active' : '',
                    ]"
                    @click="handleNavClick(item)"
                  >
                    <span v-if="isCollapsed" class="side-strip-index">{{ itemIndexLabel(item) }}</span>
                    <FolderOpen v-if="!isCollapsed && isMenuExpanded(item.path)" :size="13" class="side-strip-group__icon shrink-0" />
                    <Folder v-else-if="!isCollapsed" :size="13" class="side-strip-group__icon shrink-0" />
                    <span v-if="!isCollapsed" class="flex-1 truncate text-left">{{ item.title }}</span>
                    <span v-if="!isCollapsed" class="side-strip-group__count">{{ item.children.length }}</span>
                    <ChevronDown
                      v-if="!isCollapsed"
                      class="shrink-0 transition-transform duration-200"
                      :class="isMenuExpanded(item.path) ? 'rotate-180' : ''"
                      :size="14"
                    />
                  </button>
                </div>

                <transition name="submenu-slide">
                  <ul v-if="isMenuExpanded(item.path) && !isCollapsed" class="side-strip-group__list list-none m-0 space-y-1.5">
                    <li v-for="child in item.children" :key="child.path">
                      <PreviewThumbnail
                        :item="child"
                        :active="isActiveRoute(child.path)"
                        :page-config="previewPageConfig"
                        :page-number="resolvePageNumber(child)"
                        show-caption
                      />
                    </li>
                  </ul>
                </transition>
              </div>

              <template v-else>
                <PreviewThumbnail
                  v-if="!isCollapsed"
                  :item="item"
                  :active="isActiveRoute(item.path)"
                  :page-config="previewPageConfig"
                  :page-number="resolvePageNumber(item)"
                  show-caption
                />
                <router-link
                  v-else
                  :to="item.path"
                  class="side-strip-collapsed-link"
                  :class="{ 'side-strip-collapsed-link--active': isActiveRoute(item.path) }"
                  @mouseenter="showSimpleTooltip(item.title, $event)"
                  @mouseleave="hideSimpleTooltip()"
                >
                  <span class="side-strip-index">{{ resolvePageNumber(item) ?? itemIndexLabel(item) }}</span>
                </router-link>
              </template>
            </li>
          </ul>
        </div>
      </nav>

      <!-- 缩略图栏视图操作：切到底部缩略图、打开卡片模式 -->
      <div
        v-if="modeToggleAvailable || cardModeAvailable"
        class="side-strip-footer"
        :class="isCollapsed ? 'flex flex-col items-center gap-2' : 'flex items-center gap-1.5'"
      >
        <button
          v-if="modeToggleAvailable"
          type="button"
          class="side-strip-footer__button"
          :class="isCollapsed ? 'h-9 w-9' : 'h-8 flex-1 px-2'"
          title="切换到底部缩略图"
          aria-label="切换到底部缩略图"
          data-testid="side-preview-switch-mode"
          @click="requestMenuModeToggle"
        >
          <PanelBottom :size="15" />
          <span v-if="!isCollapsed">底部缩略图</span>
        </button>
        <button
          v-if="cardModeAvailable"
          type="button"
          class="side-strip-footer__button"
          :class="isCollapsed ? 'h-9 w-9' : 'h-8 flex-1 px-2'"
          title="卡片模式"
          aria-label="卡片模式"
          data-testid="side-preview-card-mode"
          @click="requestCardMode"
        >
          <LayoutGrid :size="15" />
          <span v-if="!isCollapsed">卡片模式</span>
        </button>
      </div>
    </aside>

    <Teleport to="body">
      <div
        v-if="simpleTooltipVisible && simpleTooltipText"
        class="side-strip-tooltip"
        :style="{ position: 'fixed', top: simpleTooltipPosition.top + 'px', left: simpleTooltipPosition.left + 'px', zIndex: 9999 }"
      >
        <div class="side-strip-tooltip__bubble">{{ simpleTooltipText }}</div>
      </div>
    </Teleport>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted, onUnmounted, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ChevronDown, Folder, FolderOpen, LayoutGrid, PanelBottom } from '@lucide/vue'
import type { MenuItem } from '@/core/types/menu'
import { isRouteActive, hasActiveChild } from '@/core/utils/route-generator'
import { DEFAULT_PAGE_CONFIG, type RuntimeMenuMode } from '@/core/utils/config'
import SidebarShellHeader from '@/runtime-shell/layouts/SidebarShellHeader.vue'
import PreviewThumbnail from '@/runtime-shell/layouts/PreviewThumbnail.vue'

interface Props {
  navigationItems: MenuItem[]
  appConfig: {
    icon?: string
    title: string
    description?: string
    page?: {
      width?: number
      height?: number
    }
    features?: {
      menuMode?: RuntimeMenuMode
    }
  }
  /** 是否允许切换到底部缩略图。 */
  modeToggleAvailable?: boolean
  /** 是否显示卡片模式入口。 */
  cardModeAvailable?: boolean
}

const props = withDefaults(defineProps<Props>(), {
  modeToggleAvailable: false,
  cardModeAvailable: false,
})

const emit = defineEmits<{
  (e: 'collapseChange', collapsed: boolean): void
  (e: 'toggle-menu-mode'): void
  (e: 'open-card-mode'): void
}>()

const route = useRoute()
const router = useRouter()

const isCollapsed = ref(false)
const expandedMenus = ref<Set<string>>(new Set())
const simpleTooltipVisible = ref(false)
const simpleTooltipText = ref('')
const simpleTooltipPosition = ref({ top: 0, left: 0 })
const simpleTooltipTimer = ref<number | null>(null)

const previewPageConfig = computed(() => {
  const width = Number(props.appConfig.page?.width)
  const height = Number(props.appConfig.page?.height)
  return {
    width: Number.isFinite(width) && width > 0 ? width : DEFAULT_PAGE_CONFIG.width,
    height: Number.isFinite(height) && height > 0 ? height : DEFAULT_PAGE_CONFIG.height,
  }
})

/** 按菜单顺序为所有叶子页面建立页码映射。 */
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

/** 获取页面序号。 */
function resolvePageNumber(item: MenuItem): number | undefined {
  return leafPageNumberMap.value.get(item.path)
}

/** 获取收起态分组序号或首字。 */
function itemIndexLabel(item: MenuItem): string {
  const index = props.navigationItems.findIndex(entry => entry.path === item.path)
  return index >= 0 ? `G${index + 1}` : item.title.charAt(0).toUpperCase()
}

const toggleCollapse = (): void => {
  isCollapsed.value = !isCollapsed.value
  emit('collapseChange', isCollapsed.value)
}

/** 请求切换到底部缩略图模式。 */
const requestMenuModeToggle = (): void => {
  emit('toggle-menu-mode')
}

/** 请求打开卡片模式。 */
const requestCardMode = (): void => {
  emit('open-card-mode')
}

const toggleMenuExpansion = (menuPath: string): void => {
  if (expandedMenus.value.has(menuPath)) {
    expandedMenus.value.delete(menuPath)
  } else {
    expandedMenus.value.add(menuPath)
  }
}

const isMenuExpanded = (menuPath: string): boolean => expandedMenus.value.has(menuPath)
const isActiveRoute = (path: string): boolean => isRouteActive(path, route.path)
const hasActiveChildRoute = (item: MenuItem): boolean => hasActiveChild(item, route.path)

const handleNavClick = (item: MenuItem): void => {
  if (item.children && item.children.length > 0) {
    const isExpanded = isMenuExpanded(item.path)
    if (!isCollapsed.value) toggleMenuExpansion(item.path)
    if (!isExpanded || isCollapsed.value) {
      const firstChild = item.children[0]
      if (firstChild) router.push(firstChild.path)
    }
  } else {
    router.push(item.path)
  }
}

const showSimpleTooltip = (text: string, event: MouseEvent): void => {
  if (simpleTooltipTimer.value) {
    clearTimeout(simpleTooltipTimer.value)
    simpleTooltipTimer.value = null
  }
  const target = event.currentTarget as HTMLElement
  const rect = target.getBoundingClientRect()
  const tooltipLeft = rect.right + 10
  const tooltipTop = rect.top + rect.height / 2
  const tooltipWidth = text.length * 8 + 24
  const viewportWidth = window.innerWidth
  let finalLeft = tooltipLeft
  if (tooltipLeft + tooltipWidth > viewportWidth) finalLeft = rect.left - tooltipWidth - 10
  const viewportHeight = window.innerHeight
  let finalTop = tooltipTop
  if (tooltipTop < 20) finalTop = 20
  else if (tooltipTop > viewportHeight - 40) finalTop = viewportHeight - 40
  simpleTooltipPosition.value = { top: finalTop, left: Math.max(12, finalLeft) }
  simpleTooltipText.value = text
  simpleTooltipVisible.value = true
}

const hideSimpleTooltip = (): void => {
  simpleTooltipTimer.value = window.setTimeout(() => {
    simpleTooltipVisible.value = false
    simpleTooltipText.value = ''
  }, 100)
}

const autoExpandCurrentRoute = (): void => {
  props.navigationItems.forEach(item => {
    if (hasActiveChild(item, route.path)) {
      expandedMenus.value.add(item.path)
    }
  })
}

watch(() => route.path, autoExpandCurrentRoute)
onMounted(autoExpandCurrentRoute)

onUnmounted(() => {
  if (simpleTooltipTimer.value) clearTimeout(simpleTooltipTimer.value)
})
</script>

<style scoped>
.side-strip-container {
  position: relative;
  z-index: var(--shell-z-nav, 100);
}

.side-strip-aside {
  position: relative;
  height: 100vh;
  display: flex;
  flex-direction: column;
  background: var(--shell-surface, #161b26);
  border-right: 1px solid var(--shell-border, rgba(255, 255, 255, 0.09));
  color: var(--shell-text-secondary, #cbd5e1);
  transition: width 220ms cubic-bezier(0.4, 0, 0.2, 1);
  overflow: hidden;
}

.side-strip-group {
  border-radius: var(--shell-radius-md, 10px);
  border: 1px solid var(--shell-border-group, rgba(255, 255, 255, 0.13));
  background: var(--shell-surface-group, rgba(255, 255, 255, 0.045));
  overflow: hidden;
  transition: border-color 150ms ease, background-color 150ms ease;
}

.side-strip-group--active {
  border-color: var(--shell-accent-border, rgba(129, 140, 248, 0.5));
  background: var(--shell-accent-subtle, rgba(99, 102, 241, 0.1));
}

.side-strip-group--collapsed {
  border: 0;
  border-radius: 0;
  background: transparent;
  overflow: visible;
}

.side-strip-group__header {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 7px 9px;
  border: 0;
  border-radius: 0;
  background: transparent;
  color: var(--shell-text-primary, #f1f5f9);
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
  transition: color 150ms ease, background-color 150ms ease;
}

.side-strip-group--expanded .side-strip-group__header {
  border-bottom: 1px solid var(--shell-border, rgba(255, 255, 255, 0.09));
}

.side-strip-group__header:hover {
  background: var(--shell-surface-hover, rgba(255, 255, 255, 0.08));
  color: var(--shell-text-primary, #f1f5f9);
}

.side-strip-group__icon {
  color: var(--shell-text-muted, #94a3b8);
}

.side-strip-group__header--active {
  color: var(--shell-accent-text, #a5b4fc);
}

.side-strip-group__header--active .side-strip-group__icon {
  color: var(--shell-accent-text, #a5b4fc);
}

.side-strip-group__header--collapsed {
  justify-content: center;
  padding: 8px 0;
  border-radius: var(--shell-radius-sm, 6px);
}

.side-strip-group__list {
  padding: 6px 5px;
}

.side-strip-group__count {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 18px;
  height: 16px;
  padding: 0 5px;
  border-radius: 9999px;
  background: var(--shell-control-bg, rgba(255, 255, 255, 0.08));
  color: var(--shell-text-muted, #94a3b8);
  font-size: 10px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
}

.side-strip-group__header--active .side-strip-group__count {
  background: var(--shell-accent-soft, rgba(99, 102, 241, 0.18));
  color: var(--shell-accent-text, #a5b4fc);
}

.side-strip-collapsed-link {
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 6px 0;
  border-radius: var(--shell-radius-md, 10px);
  color: var(--shell-text-muted, #94a3b8);
  text-decoration: none;
  transition: background-color 150ms ease, color 150ms ease;
}

.side-strip-collapsed-link:hover {
  background: var(--shell-surface-hover, rgba(255, 255, 255, 0.08));
  color: var(--shell-text-primary, #f1f5f9);
}

.side-strip-collapsed-link--active {
  background: var(--shell-accent-soft, rgba(99, 102, 241, 0.18));
  color: var(--shell-accent-text, #a5b4fc);
}

.side-strip-index {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 28px;
  height: 28px;
  border-radius: 7px;
  border: 1px solid var(--shell-border, rgba(255, 255, 255, 0.09));
  background: var(--shell-surface-elevated, #1c2333);
  font-size: 12px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
}

.side-strip-collapsed-link--active .side-strip-index {
  border-color: var(--shell-accent-border, rgba(129, 140, 248, 0.5));
  background: var(--shell-accent, #6366f1);
  color: #ffffff;
}

.side-strip-footer {
  flex-shrink: 0;
  padding: 8px 10px;
  border-top: 1px solid var(--shell-border, rgba(255, 255, 255, 0.09));
  background: var(--shell-surface-subtle, rgba(16, 20, 29, 0.6));
}

.side-strip-footer__button {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 5px;
  border: 1px solid var(--shell-border, rgba(255, 255, 255, 0.09));
  border-radius: 8px;
  background: var(--shell-surface-control, #1c2333);
  color: var(--shell-text-secondary, #cbd5e1);
  font-size: 12px;
  font-weight: 500;
  white-space: nowrap;
  cursor: pointer;
  transition: background-color 150ms ease, border-color 150ms ease, color 150ms ease;
}

.side-strip-footer__button:hover {
  background: var(--shell-surface-hover, rgba(255, 255, 255, 0.08));
  border-color: var(--shell-border-strong, rgba(255, 255, 255, 0.16));
  color: var(--shell-text-primary, #f1f5f9);
}

.side-strip-tooltip {
  pointer-events: none;
  animation: tooltipFadeIn 150ms ease-out;
}

.side-strip-tooltip__bubble {
  padding: 5px 10px;
  border-radius: var(--shell-radius-sm, 6px);
  border: 1px solid var(--shell-border-strong, rgba(255, 255, 255, 0.16));
  background: var(--shell-surface-glass-strong, rgba(16, 20, 29, 0.94));
  color: var(--shell-text-primary, #f1f5f9);
  font-size: 12px;
  white-space: nowrap;
  box-shadow: var(--shell-shadow-float, 0 14px 36px rgba(0, 0, 0, 0.45));
  transform: translateY(-50%);
}

.submenu-slide-enter-active,
.submenu-slide-leave-active {
  transition: all 200ms ease;
  overflow: hidden;
}

.submenu-slide-enter-from,
.submenu-slide-leave-to {
  max-height: 0;
  opacity: 0;
}

.submenu-slide-enter-to,
.submenu-slide-leave-from {
  max-height: 1500px;
  opacity: 1;
}

@keyframes tooltipFadeIn {
  from {
    opacity: 0;
  }
  to {
    opacity: 1;
  }
}

.side-strip-scroll::-webkit-scrollbar {
  width: 4px;
}

.side-strip-scroll::-webkit-scrollbar-track {
  background: transparent;
}

.side-strip-scroll::-webkit-scrollbar-thumb {
  background: var(--shell-scrollbar, rgba(255, 255, 255, 0.14));
  border-radius: 2px;
}

.side-strip-scroll::-webkit-scrollbar-thumb:hover {
  background: var(--shell-scrollbar-hover, rgba(255, 255, 255, 0.24));
}

.scrollbar-none::-webkit-scrollbar {
  display: none;
}
</style>
