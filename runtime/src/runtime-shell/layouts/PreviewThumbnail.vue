<!--
  文件用途：提供侧栏与底栏共用的暗色页面缩略图导航项，统一预览画框、占位态、页码角标、选中态和标题展示。
-->

<template>
  <RouterLink
    :to="item.path"
    class="preview-thumbnail group block no-underline outline-none cursor-pointer"
    :class="{
      'preview-thumbnail--active': active,
      'preview-thumbnail--with-caption': showCaption && !fillHeight,
    }"
    :style="fillHeight ? previewFrameStyle : undefined"
    :title="item.title"
    :aria-current="active ? 'page' : undefined"
    :data-preview-thumbnail-path="item.path"
  >
    <div
      class="preview-thumbnail__frame rounded-lg overflow-hidden relative"
      :class="[
        fillHeight ? 'h-full' : 'w-full',
        active ? 'preview-thumbnail__frame--active' : '',
      ]"
      :style="previewFrameStyle"
    >
      <template v-if="componentPath">
        <ViewPreview :file-path="componentPath" />
      </template>
      <div
        v-else
        class="preview-thumbnail__fallback absolute inset-0 flex items-center justify-center p-2 text-center text-xs text-wrap whitespace-normal"
      >
        <span>{{ item.title }}</span>
      </div>

      <span
        v-if="pageNumber !== undefined"
        class="preview-thumbnail__badge"
        aria-hidden="true"
      >
        {{ pageNumber }}
      </span>

      <div
        class="absolute inset-0 z-20 bg-transparent"
        aria-hidden="true"
      ></div>
      <div
        class="preview-thumbnail__scrim absolute inset-0 z-10 pointer-events-none transition-opacity"
      ></div>
    </div>

    <div
      v-if="showCaption && !fillHeight"
      class="preview-thumbnail__caption"
    >
      <span class="preview-thumbnail__caption-title">{{ item.title }}</span>
    </div>
  </RouterLink>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { RouterLink } from 'vue-router'

import ViewPreview from '@/runtime-shell/preview/ViewPreview.vue'
import type { MenuItem } from '@/core/types/menu'
import { DEFAULT_PAGE_CONFIG } from '@/core/utils/config'

interface Props {
  /** 缩略图对应的菜单项。 */
  item: MenuItem
  /** 是否匹配当前路由。 */
  active: boolean
  /** 页面画布尺寸，用于保持缩略图宽高比。 */
  pageConfig?: {
    width?: number
    height?: number
  }
  /** 是否以父容器高度作为缩略图主尺寸，底栏模式使用。 */
  fillHeight?: boolean
  /** 可选页码角标。 */
  pageNumber?: number
  /** 是否在缩略图下方显示单行标题。 */
  showCaption?: boolean
}

const props = withDefaults(defineProps<Props>(), {
  pageConfig: () => ({}),
  fillHeight: false,
  pageNumber: undefined,
  showCaption: false,
})

/**
 * 当前缩略图使用的画布尺寸。
 * @returns 合法的宽高配置；缺失时回退到默认页面尺寸
 */
const resolvedPageConfig = computed(() => {
  const width = Number(props.pageConfig?.width)
  const height = Number(props.pageConfig?.height)

  return {
    width: Number.isFinite(width) && width > 0 ? width : DEFAULT_PAGE_CONFIG.width,
    height: Number.isFinite(height) && height > 0 ? height : DEFAULT_PAGE_CONFIG.height,
  }
})

/**
 * 缩略图外框比例。
 * @returns 与页面设计稿一致的宽高比
 */
const previewFrameStyle = computed(() => ({
  aspectRatio: `${resolvedPageConfig.value.width} / ${resolvedPageConfig.value.height}`,
}))

/**
 * 解析菜单元数据中的页面组件路径。
 * @returns 可用于缩略预览的组件路径；缺失或类型不匹配时返回空字符串
 */
const componentPath = computed(() => {
  const value = props.item.meta?.componentPath
  return typeof value === 'string' ? value : ''
})
</script>

<style scoped>
.preview-thumbnail {
  border-radius: var(--shell-radius-md, 10px);
  color: var(--shell-text-secondary, #cbd5e1);
  transition: background-color 150ms ease, color 150ms ease;
}

.preview-thumbnail--with-caption {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: 6px;
}

.preview-thumbnail--with-caption:hover {
  background: var(--shell-surface-hover, rgba(255, 255, 255, 0.08));
}

.preview-thumbnail--active.preview-thumbnail--with-caption {
  background: var(--shell-accent-soft, rgba(99, 102, 241, 0.18));
}

.preview-thumbnail__frame {
  background: var(--shell-surface-elevated, #1c2333);
  border: 1px solid var(--shell-border, rgba(255, 255, 255, 0.09));
  box-shadow: 0 4px 12px rgba(0, 0, 0, 0.28);
  transition: border-color 150ms ease, box-shadow 150ms ease;
}

.preview-thumbnail:hover .preview-thumbnail__frame {
  border-color: var(--shell-border-strong, rgba(255, 255, 255, 0.16));
  box-shadow: 0 8px 18px rgba(0, 0, 0, 0.4);
}

.preview-thumbnail__frame--active {
  border-color: var(--shell-accent, #6366f1);
  box-shadow: 0 0 0 1px var(--shell-accent, #6366f1), 0 8px 20px rgba(99, 102, 241, 0.25);
}

.preview-thumbnail__fallback {
  background: var(--shell-surface-elevated, #1c2333);
  color: var(--shell-text-muted, #94a3b8);
}

.preview-thumbnail__badge {
  position: absolute;
  left: 6px;
  bottom: 6px;
  z-index: 15;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 20px;
  height: 18px;
  padding: 0 5px;
  border-radius: 5px;
  border: 1px solid rgba(255, 255, 255, 0.14);
  background: rgba(9, 11, 16, 0.78);
  color: var(--shell-text-primary, #f1f5f9);
  font-size: 10px;
  font-weight: 700;
  font-variant-numeric: tabular-nums;
  backdrop-filter: blur(6px);
  pointer-events: none;
}

.preview-thumbnail--active .preview-thumbnail__badge {
  border-color: var(--shell-accent-border, rgba(129, 140, 248, 0.5));
  background: var(--shell-accent, #6366f1);
  color: #ffffff;
}

.preview-thumbnail__scrim {
  background: linear-gradient(180deg, transparent 60%, rgba(5, 7, 9, 0.28) 100%);
  opacity: 0.75;
}

.preview-thumbnail:hover .preview-thumbnail__scrim {
  opacity: 0.35;
}

.preview-thumbnail__caption {
  display: flex;
  align-items: center;
  min-width: 0;
  padding: 0 2px;
}

.preview-thumbnail__caption-title {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 12px;
  font-weight: 500;
  line-height: 1.3;
  color: var(--shell-text-secondary, #cbd5e1);
}

.preview-thumbnail--active .preview-thumbnail__caption-title {
  color: var(--shell-text-primary, #f1f5f9);
  font-weight: 600;
}
</style>
