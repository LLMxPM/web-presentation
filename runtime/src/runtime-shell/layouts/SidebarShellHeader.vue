<!--
  文件用途：侧边导航栏共用顶部标题栏，展示项目图标、标题及侧栏折叠切换按钮。
-->

<template>
  <div class="sidebar-shell-header" :class="{ 'sidebar-shell-header--collapsed': collapsed }">
    <div v-if="!collapsed" class="sidebar-shell-header__brand">
      <AppBrandIcon
        v-if="icon"
        :name="icon"
        :alt="title"
        class="sidebar-shell-header__icon"
        :size="20"
      />
      <h1 class="sidebar-shell-header__title" :title="title">{{ title }}</h1>
    </div>

    <button
      type="button"
      class="sidebar-shell-header__toggle"
      :title="collapsed ? '展开侧边栏' : '收起侧边栏'"
      :aria-label="collapsed ? '展开侧边栏' : '收起侧边栏'"
      @click="emit('toggle-collapse')"
    >
      <ChevronLeft :size="18" class="sidebar-shell-header__chevron" :class="{ 'sidebar-shell-header__chevron--rotated': collapsed }" />
    </button>
  </div>
</template>

<script setup lang="ts">
import { ChevronLeft } from '@lucide/vue'
import AppBrandIcon from '@/runtime-shell/layouts/AppBrandIcon.vue'

defineProps<{
  title: string
  icon?: string
  collapsed: boolean
}>()

const emit = defineEmits<{
  'toggle-collapse': []
}>()
</script>

<style scoped>
.sidebar-shell-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  height: 48px;
  padding: 0 10px 0 14px;
  border-bottom: 1px solid var(--shell-border, rgba(255, 255, 255, 0.09));
  background: var(--shell-surface-subtle, rgba(16, 20, 29, 0.6));
  flex-shrink: 0;
}

.sidebar-shell-header--collapsed {
  justify-content: center;
  padding: 0;
}

.sidebar-shell-header__brand {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
  flex: 1;
}

.sidebar-shell-header__icon {
  flex-shrink: 0;
}

.sidebar-shell-header__title {
  margin: 0;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 14px;
  font-weight: 600;
  line-height: 1.3;
  color: var(--shell-text-primary, #f1f5f9);
}

.sidebar-shell-header__toggle {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: var(--shell-control-sm, 28px);
  height: var(--shell-control-sm, 28px);
  border: 1px solid transparent;
  border-radius: var(--shell-radius-sm, 6px);
  background: transparent;
  color: var(--shell-text-muted, #94a3b8);
  cursor: pointer;
  flex-shrink: 0;
  transition: background-color 150ms ease, color 150ms ease;
}

.sidebar-shell-header__toggle:hover {
  background: var(--shell-surface-hover, rgba(255, 255, 255, 0.08));
  color: var(--shell-text-primary, #f1f5f9);
}

.sidebar-shell-header__chevron {
  transition: transform 200ms ease;
}

.sidebar-shell-header__chevron--rotated {
  transform: rotate(180deg);
}
</style>
