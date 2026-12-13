<!--
  文件用途：页面预览组件，支持只读缩略壳层与可交互的编辑器单页预览。
  主要职责：
  1. 根据页面逻辑路径加载本地内建页或远程发布页模块；
  2. 使用项目配置指定的页面画布按比例缩放；
  3. 供侧边栏缩略图、演讲小窗、卡片模式与 Editor 单页预览复用。
-->

<template>
  <div
    :ref="setContainerRef"
    class="w-full h-full flex items-center justify-center overflow-hidden"
    v-bind="executionAttrs"
    :data-runtime-view-preview-state="previewState"
    :data-runtime-view-preview-message="previewStateMessage"
  >
    <ScaledCanvasViewport
      :is-fullscreen="false"
      :scale="scale"
      :design-width="effectiveDesignWidth"
      :design-height="effectiveDesignHeight"
      :framed="executionContext === 'interactive-preview'"
    >
      <div
        v-bind="inert ? { inert: true } : {}"
        class="runtime-view-preview-source"
        :class="{ 'runtime-view-preview-source--unavailable': Boolean(staticIssue) }"
        :style="previewContentStyles"
      >
        <div v-if="previewState === 'loading'" class="runtime-view-preview-placeholder runtime-view-preview-placeholder--loading">
          <span class="runtime-view-preview-skeleton" aria-hidden="true"></span>
          <span class="runtime-view-preview-placeholder-text">正在加载页面预览...</span>
        </div>
        <div v-else-if="previewState === 'empty'" class="runtime-view-preview-placeholder">
          <span class="runtime-view-preview-placeholder-text">未找到可预览页面</span>
        </div>
        <div v-else-if="previewState === 'error'" class="runtime-view-preview-placeholder runtime-view-preview-placeholder--error">
          <span class="runtime-view-preview-placeholder-text">{{ previewStateMessage || '页面预览加载失败' }}</span>
        </div>
        <component :is="previewComponent" v-else-if="previewComponent" :key="refreshKey" />
        <div v-if="staticIssue" class="runtime-view-preview-placeholder runtime-view-preview-static-placeholder" role="status">
          <span class="runtime-view-preview-placeholder-text">{{ staticIssue }}</span>
        </div>
      </div>
    </ScaledCanvasViewport>
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, onUnmounted, ref, shallowRef, watch, type Component } from 'vue'

import ScaledCanvasViewport from '@runtime-kit/internal/components/viewport/ScaledCanvasViewport.vue'
import { executionAttributes, provideRuntimeExecutionScope } from '@/core/execution/execution-scope'
import type { ExecutionContextKind } from '@/core/execution/execution-policy'
import { appPageConfig } from '@/core/utils/config'
import { buildPageContentScaleStyles } from '@/core/utils/page-scale'
import { createRafResizeObserver } from '@/core/utils/resize-observer'
import { importViewModule } from '@/core/utils/view-module'
import { settleStaticPresentation } from '@/core/static-presentation/registry'
import { isStaticExecution } from '@/core/static-presentation/types'
import { waitForEditorVisualAssets } from '@/core/utils/visual-assets'

interface Props {
  filePath: string
  designWidth?: number
  designHeight?: number
  scaleLimit?: number
  refreshToken?: number
  /** 是否将预览内容设为 inert。缩略图默认拦截交互；Editor 主预览需关闭以允许文字选中。 */
  inert?: boolean
  /** 预览内容的执行上下文；缩略图、演讲小窗和卡片默认按静态禁播处理。 */
  executionContext?: ExecutionContextKind
}

const props = withDefaults(defineProps<Props>(), {
  designWidth: undefined,
  designHeight: undefined,
  scaleLimit: 3,
  refreshToken: 0,
  inert: true,
  executionContext: 'thumbnail'
})

const execution = provideRuntimeExecutionScope(computed(() => props.executionContext))
const executionAttrs = computed(() => executionAttributes(execution.value))

const emit = defineEmits<{
  'state-change': [payload: { state: 'loading' | 'ready' | 'error' | 'empty'; message: string }]
}>()

const previewComponent = shallowRef<Component | null>(null)
const containerRef = ref<HTMLElement | null>(null)
const scale = ref(1)
const refreshKey = ref(0)
const previewState = ref<'loading' | 'ready' | 'error' | 'empty'>('loading')
const previewStateMessage = ref('')
const staticIssue = ref('')
let previewGeneration = 0
let visualController: AbortController | null = null
let resizeObserver: ResizeObserver | null = null

/**
 * 当前生效的设计宽度；优先使用组件入参，否则回退到项目配置。
 */
const effectiveDesignWidth = computed(() => props.designWidth || appPageConfig.value.width)

/**
 * 当前生效的设计高度；优先使用组件入参，否则回退到项目配置。
 */
const effectiveDesignHeight = computed(() => props.designHeight || appPageConfig.value.height)

/**
 * 单页预览内容作用域样式。
 * @returns 与整项目预览一致的字号和间距变量
 */
const previewContentStyles = computed(() => (
  buildPageContentScaleStyles()
))

/**
 * 记录预览容器并监听尺寸变化。
 * @param element 容器 DOM 引用
 */
function setContainerRef(element: Element | null): void {
  containerRef.value = element instanceof HTMLElement ? element : null
  bindResizeObserver()
}

/**
 * 绑定尺寸监听器并立即计算一次缩放比例。
 */
function bindResizeObserver(): void {
  resizeObserver?.disconnect()
  computeScale()
  if (!containerRef.value) {
    return
  }

  resizeObserver = createRafResizeObserver(() => computeScale())
  resizeObserver.observe(containerRef.value)
}

/**
 * 根据容器大小计算缩放比例。
 */
function computeScale(): void {
  if (!containerRef.value) {
    return
  }

  const availableWidth = containerRef.value.clientWidth
  const availableHeight = containerRef.value.clientHeight
  const scaleX = availableWidth / effectiveDesignWidth.value
  const scaleY = availableHeight / effectiveDesignHeight.value
  scale.value = Math.min(scaleX, scaleY, props.scaleLimit)
}

/**
 * 加载预览页面模块。
 */
async function loadPreviewComponent(): Promise<void> {
  const generation = ++previewGeneration
  visualController?.abort()
  visualController = new AbortController()
  const signal = visualController.signal
  staticIssue.value = ''
  setPreviewState('loading')
  emitPreviewState()
  previewComponent.value = null
  if (!props.filePath) {
    setPreviewState('empty', '未找到可预览页面')
    emitPreviewState()
    refreshKey.value += 1
    return
  }

  try {
    const module = await importViewModule(props.filePath)
    if (generation !== previewGeneration) return
    if (!module?.default) {
      setPreviewState('error', '页面模块缺少默认导出')
      return
    }
    previewComponent.value = module.default
    setPreviewState('ready')
  } catch (error) {
    if (generation !== previewGeneration) return
    console.error('缩略预览加载失败：', error)
    setPreviewState('error', error instanceof Error ? error.message : `页面加载失败：${props.filePath}`)
  } finally {
    if (generation !== previewGeneration) return
    refreshKey.value += 1
    await nextTick()
    if (generation !== previewGeneration) return
    if (previewState.value === 'ready' && containerRef.value && isStaticExecution(execution.value.kind)) {
      const receipt = await settleStaticPresentation(containerRef.value)
      if (generation !== previewGeneration) return
      if (execution.value.kind === 'thumbnail' && receipt.status !== 'ready') {
        staticIssue.value = receipt.message || '页面无法静态呈现'
      } else if (execution.value.kind === 'thumbnail') {
        try {
          const result = await waitForEditorVisualAssets({ root: containerRef.value, staticMedia: true, includeAnimations: false, signal })
          if (generation !== previewGeneration) return
          if (!result.ok) staticIssue.value = [...result.failed, ...result.pending][0]?.message || '静态资源未就绪'
        } catch (error) {
          if (signal.aborted || generation !== previewGeneration) return
          staticIssue.value = error instanceof Error ? error.message : '静态资源准备失败'
        }
      }
    }
    computeScale()
    emitPreviewState()
  }
}

/**
 * 统一更新预览状态。
 * @param state 最新状态
 * @param message 可展示的状态说明
 */
function setPreviewState(state: 'loading' | 'ready' | 'error' | 'empty', message = ''): void {
  previewState.value = state
  previewStateMessage.value = message
}

/** 在 DOM 状态提交后把当前预览状态通知给宿主页。 */
function emitPreviewState(): void {
  emit('state-change', { state: previewState.value, message: previewStateMessage.value })
}

watch(() => props.filePath, () => {
  loadPreviewComponent()
}, { immediate: true })

watch(() => props.refreshToken, () => {
  loadPreviewComponent()
})

watch([effectiveDesignWidth, effectiveDesignHeight], () => {
  computeScale()
})

onUnmounted(() => {
  previewGeneration += 1
  visualController?.abort()
  resizeObserver?.disconnect()
  resizeObserver = null
})
</script>

<style scoped>
.runtime-view-preview-source {
  position: relative;
  width: 100%;
  height: 100%;
  overflow: auto;
}

.runtime-view-preview-placeholder {
  position: relative;
  width: 100%;
  height: 100%;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 14px;
  padding: 24px;
  box-sizing: border-box;
  color: var(--shell-text-muted, #94a3b8);
  background: var(--shell-surface, #161b26);
  font-size: 14px;
  text-align: center;
}

.runtime-view-preview-placeholder--loading {
  overflow: hidden;
  background:
    radial-gradient(circle at 50% 45%, var(--shell-stage-glow, rgba(99, 102, 241, 0.08)), transparent 60%),
    var(--shell-surface, #161b26);
}

.runtime-view-preview-skeleton {
  position: relative;
  width: 48px;
  height: 4px;
  border-radius: 9999px;
  background: var(--shell-control-bg, rgba(255, 255, 255, 0.08));
  overflow: hidden;
}

.runtime-view-preview-skeleton::after {
  content: '';
  position: absolute;
  inset: 0;
  border-radius: inherit;
  background: var(--shell-accent-text, #a5b4fc);
  animation: preview-skeleton-pulse 1.4s ease-in-out infinite;
}

@keyframes preview-skeleton-pulse {
  0%,
  100% {
    opacity: 0.25;
    transform: translateX(-45%);
  }

  50% {
    opacity: 0.85;
    transform: translateX(45%);
  }
}

.runtime-view-preview-placeholder-text {
  max-width: 80%;
  line-height: 1.5;
}

.runtime-view-preview-placeholder--error {
  color: var(--shell-danger, #f87171);
  background: linear-gradient(180deg, var(--shell-danger-soft, rgba(239, 68, 68, 0.14)), var(--shell-surface, #161b26));
}

.runtime-view-preview-source--unavailable > :not(.runtime-view-preview-static-placeholder) {
  visibility: hidden;
}

.runtime-view-preview-static-placeholder {
  position: absolute;
  inset: 0;
}
</style>
