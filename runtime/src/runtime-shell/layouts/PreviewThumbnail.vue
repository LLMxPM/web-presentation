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
      'preview-thumbnail--compact': fillHeight,
    }"
    :style="fillHeight ? compactThumbnailStyle : undefined"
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
 * 紧凑横排态的缩略图样式，提供宽高比数值以支持外层以确定高度推导宽度。
 * @returns 包含 aspect-ratio 与 --preview-thumb-aspect 的样式对象
 */
const compactThumbnailStyle = computed(() => ({
  ...previewFrameStyle.value,
  '--preview-thumb-aspect': String(resolvedPageConfig.value.width / resolvedPageConfig.value.height),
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

.preview-thumbnail:focus-visible {
  outline: 2px solid var(--shell-accent, #6366f1);
  outline-offset: 2px;
}

.preview-thumbnail--with-caption {
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding: 5px;
}

.preview-thumbnail--with-caption:hover {
  background: var(--shell-surface-hover, rgba(255, 255, 255, 0.08));
}

.preview-thumbnail--active.preview-thumbnail--with-caption {
  background: var(--shell-accent-subtle, rgba(99, 102, 241, 0.1));
}

.preview-thumbnail__frame {
  isolation: isolate;
  background: var(--shell-surface-elevated, #1c2333);
  border: 1px solid var(--shell-border, rgba(255, 255, 255, 0.09));
  box-shadow: var(--shell-shadow-thumb, 0 4px 12px rgba(0, 0, 0, 0.3));
  transition: border-color 150ms ease, box-shadow 150ms ease;
}

.preview-thumbnail--compact {
  height: var(--preview-thumb-height, 100%);
  width: calc(var(--preview-thumb-height) * var(--preview-thumb-aspect));
}

.preview-thumbnail--compact .preview-thumbnail__frame {
  width: 100%;
  height: 100%;
  border-radius: 6px;
}

.preview-thumbnail:hover .preview-thumbnail__frame {
  border-color: var(--shell-border-strong, rgba(255, 255, 255, 0.16));
  box-shadow: var(--shell-shadow-thumb-hover, 0 8px 18px rgba(0, 0, 0, 0.42));
}

.preview-thumbnail__frame--active {
  border-color: var(--shell-accent, #6366f1);
  box-shadow: var(--shell-shadow-thumb-active, 0 0 0 2px var(--shell-accent, #6366f1), 0 6px 16px rgba(99, 102, 241, 0.28));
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
  border: 1px solid var(--shell-badge-border, rgba(255, 255, 255, 0.16));
  background: var(--shell-badge-bg, rgba(9, 11, 16, 0.76));
  color: var(--shell-badge-text, #f8fafc);
  font-size: 10px;
  font-weight: 700;
  line-height: 1;
  font-variant-numeric: tabular-nums;
  backdrop-filter: blur(6px);
  pointer-events: none;
}

.preview-thumbnail--compact .preview-thumbnail__badge {
  left: 4px;
  bottom: 4px;
  min-width: 17px;
  height: 15px;
  padding: 0 4px;
  border-radius: 4px;
  font-size: 9px;
}

.preview-thumbnail--active .preview-thumbnail__badge {
  border-color: transparent;
  background: var(--shell-accent, #6366f1);
  color: #ffffff;
}

.preview-thumbnail__scrim {
  background: transparent;
  box-shadow: inset 0 0 0 1px rgba(255, 255, 255, 0.04);
  opacity: 1;
}

.preview-thumbnail:hover .preview-thumbnail__scrim {
  opacity: 0.75;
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
  font-size: 11.5px;
  font-weight: 500;
  line-height: 1.3;
  color: var(--shell-text-muted, #94a3b8);
  transition: color 150ms ease;
}

.preview-thumbnail:hover .preview-thumbnail__caption-title {
  color: var(--shell-text-primary, #f1f5f9);
}

.preview-thumbnail--active .preview-thumbnail__caption-title {
  color: var(--shell-accent-text, #a5b4fc);
  font-weight: 600;
}
</style>
