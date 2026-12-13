<!-- 文件用途：响应式暗色侧边导航栏，负责应用标题、目录折叠与悬浮子菜单（纯文本导航模式）。 -->
<template>
  <div class="sidebar-shell-container">
    <aside
      class="sidebar-shell-aside"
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
          class="h-full overflow-y-auto overflow-x-hidden px-2 py-2.5 sidebar-scroll"
          :class="isCollapsed ? 'scrollbar-none' : ''"
        >
          <ul class="list-none m-0 p-0 space-y-1">
            <li v-for="item in navigationItems" :key="item.path">
              <div v-if="item.children && item.children.length > 0" class="relative">
                <div
                  class="relative"
                  @mouseenter="isCollapsed ? showHoverMenu(item.path, $event) : null"
                  @mouseleave="isCollapsed ? hideHoverMenu() : null"
                >
                  <button
                    type="button"
                    class="sidebar-nav-item w-full text-left"
                    :class="[
                      isCollapsed ? 'sidebar-nav-item--collapsed' : '',
                      isActiveRoute(item.path)
                        ? 'sidebar-nav-item--active'
                        : hasActiveChildRoute(item)
                          ? 'sidebar-nav-item--parent-active'
                          : '',
                    ]"
                    @click="handleNavClick(item)"
                  >
                    <span v-if="isCollapsed" class="sidebar-nav-index">{{ itemIndexLabel(item) }}</span>
                    <span v-if="!isCollapsed" class="flex-1 truncate">{{ item.title }}</span>
                    <ChevronDown
                      v-if="!isCollapsed"
                      class="ml-auto shrink-0 transition-transform duration-200 text-[var(--shell-text-subtle)]"
                      :class="isMenuExpanded(item.path) ? 'rotate-180' : ''"
                      :size="15"
                    />
                  </button>

                  <Teleport to="body">
                    <div
                      v-if="isCollapsed && hoverMenuVisible === item.path"
                      class="sidebar-popover"
                      :style="{ position: 'fixed', top: hoverMenuPosition.top + 'px', left: hoverMenuPosition.left + 'px', zIndex: 9999 }"
                      @mouseenter="keepHoverMenu"
                      @mouseleave="hideHoverMenu"
                    >
                      <div class="sidebar-popover__card">
                        <div class="sidebar-popover__header">{{ item.title }}</div>
                        <ul class="list-none m-0 p-0 space-y-0.5">
                          <li v-for="child in item.children" :key="child.path">
                            <router-link
                              :to="child.path"
                              class="sidebar-popover__link"
                              :class="{ 'sidebar-popover__link--active': isActiveRoute(child.path) }"
                            >
                              <span class="truncate">{{ child.title }}</span>
                            </router-link>
                          </li>
                        </ul>
                      </div>
                    </div>
                  </Teleport>
                </div>

                <transition name="submenu-slide">
                  <ul v-if="isMenuExpanded(item.path) && !isCollapsed" class="sidebar-submenu">
                    <li v-for="child in item.children" :key="child.path">
                      <router-link
                        :to="child.path"
                        class="sidebar-subitem"
                        :class="{ 'sidebar-subitem--active': isActiveRoute(child.path) }"
                      >
                        <span class="truncate">{{ child.title }}</span>
                      </router-link>
                    </li>
                  </ul>
                </transition>
              </div>

              <div
                v-else
                @mouseenter="isCollapsed ? showSimpleTooltip(item.title, $event) : null"
                @mouseleave="isCollapsed ? hideSimpleTooltip() : null"
              >
                <router-link
                  :to="item.path"
                  class="sidebar-nav-item"
                  :class="[
                    isCollapsed ? 'sidebar-nav-item--collapsed' : '',
                    isActiveRoute(item.path) ? 'sidebar-nav-item--active' : '',
                  ]"
                >
                  <span v-if="isCollapsed" class="sidebar-nav-index">{{ itemIndexLabel(item) }}</span>
                  <span v-if="!isCollapsed" class="flex-1 truncate">{{ item.title }}</span>
                </router-link>
              </div>
            </li>
          </ul>
        </div>
      </nav>

      <div
        v-if="cardModeAvailable"
        class="sidebar-shell-footer"
        :class="isCollapsed ? 'sidebar-shell-footer--collapsed' : ''"
      >
        <button
          type="button"
          class="sidebar-footer-button"
          :class="isCollapsed ? 'sidebar-footer-button--icon' : 'sidebar-footer-button--full'"
          title="卡片模式 (O)"
          aria-label="卡片模式"
          data-testid="sidebar-card-mode"
          @click="emit('open-card-mode')"
        >
          <LayoutGrid :size="15" />
          <span v-if="!isCollapsed">卡片模式</span>
        </button>
      </div>
    </aside>

    <Teleport to="body">
      <div
        v-if="simpleTooltipVisible && simpleTooltipText"
        class="sidebar-tooltip"
        :style="{ position: 'fixed', top: simpleTooltipPosition.top + 'px', left: simpleTooltipPosition.left + 'px', zIndex: 9999 }"
      >
        <div class="sidebar-tooltip__bubble">{{ simpleTooltipText }}</div>
      </div>
    </Teleport>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, watch, onMounted, onUnmounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ChevronDown, LayoutGrid } from '@lucide/vue'
import type { MenuItem } from '@/core/types/menu'
import { isRouteActive, hasActiveChild } from '@/core/utils/route-generator'
import SidebarShellHeader from '@/runtime-shell/layouts/SidebarShellHeader.vue'

interface Props {
  navigationItems: MenuItem[]
  appConfig: {
    icon?: string
    title: string
    description?: string
  }
  /** 是否显示卡片模式入口。 */
  cardModeAvailable?: boolean
}

const props = withDefaults(defineProps<Props>(), {
  cardModeAvailable: false,
})

const emit = defineEmits<{
  (e: 'collapseChange', collapsed: boolean): void
  (e: 'open-card-mode'): void
}>()

const route = useRoute()
const router = useRouter()

const isCollapsed = ref(false)
const expandedMenus = ref<Set<string>>(new Set())

const hoverMenuVisible = ref<string | null>(null)
const hoverMenuPosition = ref({ top: 0, left: 0 })
const hoverMenuTimer = ref<number | null>(null)

const simpleTooltipVisible = ref(false)
const simpleTooltipText = ref('')
const simpleTooltipPosition = ref({ top: 0, left: 0 })
const simpleTooltipTimer = ref<number | null>(null)

/** 建立顶层菜单顺序索引，收起态优先展示序号而非模糊首字。 */
const topLevelOrderMap = computed(() => {
  const map = new Map<string, number>()
  props.navigationItems.forEach((item, index) => {
    map.set(item.path, index + 1)
  })
  return map
})

/** 获取收起态简短索引文本。 */
function itemIndexLabel(item: MenuItem): string {
  const index = topLevelOrderMap.value.get(item.path)
  return index !== undefined ? String(index) : item.title.charAt(0).toUpperCase()
}

const toggleCollapse = (): void => {
  isCollapsed.value = !isCollapsed.value
  emit('collapseChange', isCollapsed.value)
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

const showHoverMenu = (itemPath: string, event: MouseEvent): void => {
  if (hoverMenuTimer.value) clearTimeout(hoverMenuTimer.value)
  const target = event.currentTarget as HTMLElement
  const rect = target.getBoundingClientRect()
  const item = props.navigationItems.find(nav => nav.path === itemPath)
  const menuLeft = rect.right + 8
  const menuTop = rect.top
  const menuWidth = 220
  const viewportWidth = window.innerWidth
  let finalLeft = menuLeft
  if (menuLeft + menuWidth > viewportWidth) finalLeft = rect.left - menuWidth - 8
  const menuHeight = item?.children ? item.children.length * 36 + 52 : 96
  const viewportHeight = window.innerHeight
  let finalTop = menuTop
  if (menuTop + menuHeight > viewportHeight) finalTop = viewportHeight - menuHeight - 16
  hoverMenuPosition.value = { top: Math.max(16, finalTop), left: Math.max(16, finalLeft) }
  hoverMenuVisible.value = itemPath
}

const hideHoverMenu = (): void => {
  hoverMenuTimer.value = window.setTimeout(() => {
    hoverMenuVisible.value = null
  }, 100)
}

const keepHoverMenu = (): void => {
  if (hoverMenuTimer.value) {
    clearTimeout(hoverMenuTimer.value)
    hoverMenuTimer.value = null
  }
}

const showSimpleTooltip = (text: string, event: MouseEvent): void => {
  if (simpleTooltipTimer.value) clearTimeout(simpleTooltipTimer.value)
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
  if (hoverMenuTimer.value) clearTimeout(hoverMenuTimer.value)
  if (simpleTooltipTimer.value) clearTimeout(simpleTooltipTimer.value)
})
</script>

<style scoped>
.sidebar-shell-container {
  position: relative;
  z-index: var(--shell-z-nav, 100);
}

.sidebar-shell-aside {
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

.sidebar-nav-item {
  display: flex;
  align-items: center;
  gap: 8px;
  min-height: 36px;
  padding: 7px 12px;
  border: 0;
  border-radius: var(--shell-radius-md, 10px);
  background: transparent;
  color: var(--shell-text-secondary, #cbd5e1);
  font-size: 13px;
  font-weight: 500;
  text-decoration: none;
  cursor: pointer;
  transition: background-color 150ms ease, color 150ms ease;
}

.sidebar-nav-item:hover {
  background: var(--shell-surface-hover, rgba(255, 255, 255, 0.08));
  color: var(--shell-text-primary, #f1f5f9);
}

.sidebar-nav-item--collapsed {
  justify-content: center;
  padding: 8px 0;
}

.sidebar-nav-item--parent-active {
  background: var(--shell-accent-subtle, rgba(99, 102, 241, 0.1));
  color: var(--shell-accent-text, #a5b4fc);
}

.sidebar-nav-item--active {
  background: var(--shell-accent-soft, rgba(99, 102, 241, 0.18));
  color: var(--shell-text-primary, #f1f5f9);
  font-weight: 600;
  box-shadow: inset 2px 0 0 var(--shell-accent, #6366f1);
}

.sidebar-nav-index {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 24px;
  height: 24px;
  border-radius: 6px;
  font-size: 12px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
}

.sidebar-submenu {
  list-style: none;
  margin: 4px 0 2px;
  padding: 2px 0 2px 12px;
  border-left: 1px solid var(--shell-border, rgba(255, 255, 255, 0.09));
  margin-left: 14px;
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.sidebar-subitem {
  display: flex;
  align-items: center;
  min-height: 32px;
  padding: 5px 10px;
  border-radius: var(--shell-radius-sm, 6px);
  color: var(--shell-text-muted, #94a3b8);
  font-size: 13px;
  text-decoration: none;
  transition: background-color 150ms ease, color 150ms ease;
}

.sidebar-subitem:hover {
  background: var(--shell-surface-hover, rgba(255, 255, 255, 0.08));
  color: var(--shell-text-primary, #f1f5f9);
}

.sidebar-subitem--active {
  background: var(--shell-accent-soft, rgba(99, 102, 241, 0.18));
  color: var(--shell-accent-text, #a5b4fc);
  font-weight: 600;
}

.sidebar-shell-footer {
  flex-shrink: 0;
  padding: 8px 10px;
  border-top: 1px solid var(--shell-border, rgba(255, 255, 255, 0.09));
  background: var(--shell-surface-subtle, rgba(16, 20, 29, 0.6));
  display: flex;
  align-items: center;
  gap: 6px;
}

.sidebar-shell-footer--collapsed {
  flex-direction: column;
  padding: 8px;
}

.sidebar-footer-button {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  border: 1px solid var(--shell-border, rgba(255, 255, 255, 0.09));
  border-radius: 8px;
  background: var(--shell-surface-control, #1c2333);
  color: var(--shell-text-secondary, #cbd5e1);
  font-size: 12px;
  font-weight: 500;
  cursor: pointer;
  transition: background-color 150ms ease, border-color 150ms ease, color 150ms ease;
}

.sidebar-footer-button:hover {
  background: var(--shell-surface-hover, rgba(255, 255, 255, 0.08));
  border-color: var(--shell-border-strong, rgba(255, 255, 255, 0.16));
  color: var(--shell-text-primary, #f1f5f9);
}

.sidebar-footer-button--full {
  flex: 1;
  height: var(--shell-control-md, 32px);
  padding: 0 10px;
}

.sidebar-footer-button--icon {
  width: 36px;
  height: 36px;
}

.sidebar-popover {
  pointer-events: auto;
  animation: sidebarPopoverIn 160ms ease-out;
}

.sidebar-popover__card {
  min-width: 196px;
  max-width: 260px;
  padding: 8px;
  border-radius: var(--shell-radius-md, 10px);
  border: 1px solid var(--shell-border-strong, rgba(255, 255, 255, 0.16));
  background: var(--shell-surface-glass-strong, rgba(16, 20, 29, 0.94));
  box-shadow: var(--shell-shadow-dialog, 0 28px 64px rgba(0, 0, 0, 0.65));
  backdrop-filter: blur(16px);
}

.sidebar-popover__header {
  padding: 4px 8px 8px;
  margin-bottom: 4px;
  border-bottom: 1px solid var(--shell-border, rgba(255, 255, 255, 0.09));
  font-size: 12px;
  font-weight: 600;
  color: var(--shell-text-primary, #f1f5f9);
}

.sidebar-popover__link {
  display: flex;
  align-items: center;
  padding: 6px 8px;
  border-radius: var(--shell-radius-sm, 6px);
  color: var(--shell-text-secondary, #cbd5e1);
  font-size: 13px;
  text-decoration: none;
  transition: background-color 150ms ease, color 150ms ease;
}

.sidebar-popover__link:hover {
  background: var(--shell-surface-hover, rgba(255, 255, 255, 0.08));
  color: var(--shell-text-primary, #f1f5f9);
}

.sidebar-popover__link--active {
  background: var(--shell-accent-soft, rgba(99, 102, 241, 0.18));
  color: var(--shell-accent-text, #a5b4fc);
  font-weight: 600;
}

.sidebar-tooltip {
  pointer-events: none;
  animation: sidebarTooltipIn 150ms ease-out;
}

.sidebar-tooltip__bubble {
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
  max-height: 600px;
  opacity: 1;
}

@keyframes sidebarPopoverIn {
  from {
    opacity: 0;
    transform: translateX(-4px);
  }
  to {
    opacity: 1;
    transform: translateX(0);
  }
}

@keyframes sidebarTooltipIn {
  from {
    opacity: 0;
  }
  to {
    opacity: 1;
  }
}

.sidebar-scroll::-webkit-scrollbar {
  width: 4px;
}

.sidebar-scroll::-webkit-scrollbar-track {
  background: transparent;
}

.sidebar-scroll::-webkit-scrollbar-thumb {
  background: var(--shell-scrollbar, rgba(255, 255, 255, 0.14));
  border-radius: 2px;
}

.sidebar-scroll::-webkit-scrollbar-thumb:hover {
  background: var(--shell-scrollbar-hover, rgba(255, 255, 255, 0.24));
}

.scrollbar-none::-webkit-scrollbar {
  display: none;
}
</style>
