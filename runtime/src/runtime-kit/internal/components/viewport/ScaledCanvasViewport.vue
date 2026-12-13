<!--
  文件用途：Runtime 内部预览缩放容器，按目标宽高比缩放页面内容，并由外层舞台框承载不变形的圆角与阴影。
-->

<template>
  <div
    class="scaled-canvas-stage"
    :class="{
      'scaled-canvas-stage--fullscreen': isFullscreen,
      'scaled-canvas-stage--unframed': !framed,
    }"
    :style="stageStyle"
  >
    <div
      class="scaled-canvas-viewport"
      :class="{ 'scaled-canvas-viewport--fullscreen': isFullscreen }"
      :style="containerStyle"
    >
      <slot />
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'

/**
 * Runtime 内部缩放容器。
 * 说明：容器不参与页面内容尺寸计算，仅接收外部计算好的缩放比例并应用。
 */
defineOptions({
  name: 'ScaledCanvasViewport',
})

/**
 * 组件入参
 */
const props = withDefaults(defineProps<{
  /** 设计宽度 */
  designWidth?: number
  /** 设计高度 */
  designHeight?: number
  /** 是否全屏 */
  isFullscreen: boolean
  /** 外部计算后的缩放比例 */
  scale: number
  /** 是否渲染舞台圆角、描边与景深阴影（缩略图等自带边框的场景可关闭）。 */
  framed?: boolean
}>(), {
  designWidth: 1920,
  designHeight: 1080,
  framed: true,
})

/**
 * 归一化后的非负缩放比例，防止极端窗口尺寸下出现负宽高。
 */
const safeScale = computed(() => (Number.isFinite(props.scale) && props.scale > 0 ? props.scale : 0))

/**
 * 外层舞台容器样式，使用缩放后的真实视觉尺寸裁切，避免圆角随 transform 变形。
 */
const stageStyle = computed(() => ({
  width: `${props.designWidth * safeScale.value}px`,
  height: `${props.designHeight * safeScale.value}px`,
}))

/**
 * 计算容器样式
 * 功能：将传入的等比缩放比例应用于插槽内容容器
 */
const containerStyle = computed(() => {
  return {
    transform: `scale(${safeScale.value})`,
    width: `${props.designWidth}px`,
    height: `${props.designHeight}px`,
  }
})
</script>

<style scoped>
.scaled-canvas-stage {
  position: relative;
  overflow: hidden;
  border-radius: 8px;
  border: 0;
  box-shadow:
    0 0 0 1px var(--shell-canvas-border, rgba(255, 255, 255, 0.1)),
    var(--shell-shadow-canvas, 0 20px 50px rgba(0, 0, 0, 0.4));
  flex-shrink: 0;
}

.scaled-canvas-stage--unframed {
  border: 0;
  border-radius: 0;
  box-shadow: none;
}

.scaled-canvas-stage--fullscreen {
  border: 0;
  border-radius: 0;
  box-shadow: none;
}

.scaled-canvas-viewport {
  position: relative;
  transform-origin: top left;
  overflow: hidden;
  flex-shrink: 0;
}

.scaled-canvas-viewport--fullscreen {
  transform-origin: top left;
}

.scaled-canvas-viewport > * {
  width: 100%;
  height: 100%;
  overflow: auto;
}

@media (max-width: 768px) {
  .scaled-canvas-stage {
    padding: 0;
  }
}
</style>
