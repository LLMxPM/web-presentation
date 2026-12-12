<!--
  文件用途：页面导出弹窗，负责选择导出方式与范围、展示进度和结果；执行与取消逻辑见 useExportRunner。
-->

<template>
  <div
    v-if="isVisible"
    class="export-dialog-backdrop fixed inset-0 flex items-center justify-center px-4 py-6"
    role="dialog" aria-modal="true" aria-labelledby="export-dialog-title" @click.self="closeDialog">
    <div
      class="export-dialog-card flex max-h-[min(760px,calc(100vh-48px))] w-full max-w-[700px] flex-col overflow-hidden">
      <header class="export-dialog-header flex items-center justify-between px-6 py-4">
        <div class="min-w-0">
          <h3 id="export-dialog-title" class="text-lg font-semibold tracking-tight text-[var(--shell-text-primary)]">
            导出
          </h3>
          <p class="mt-0.5 text-xs text-[var(--shell-text-muted)]">
            选择文件格式和页面范围
          </p>
        </div>
        <button
          type="button"
          class="export-dialog-close inline-flex h-8 w-8 items-center justify-center rounded-md transition-colors disabled:cursor-not-allowed disabled:opacity-40"
          :disabled="isExporting" aria-label="关闭导出弹窗" @click="closeDialog">
          <X :size="18" />
        </button>
      </header>

      <main class="flex-1 overflow-y-auto px-6 py-5">
        <form v-if="!isExporting && !exportResult" class="space-y-5" @submit.prevent="startExport">
          <section class="space-y-2.5">
            <div class="flex items-center justify-between gap-4">
              <h4 class="text-xs font-semibold uppercase tracking-wider text-[var(--shell-text-muted)]">
                生成方式
              </h4>
              <span class="text-xs text-[var(--shell-text-subtle)]">选择合适的导出格式</span>
            </div>
            <div class="grid gap-3 sm:grid-cols-3">
              <label
                v-for="option in methodOptions" :key="option.value"
                class="export-option-card group cursor-pointer p-3.5 transition-all"
                :class="exportMethod === option.value ? 'export-option-card--active' : ''">
                <input v-model="exportMethod" type="radio" :value="option.value" class="sr-only">
                <span class="flex items-start gap-3">
                  <span
                    class="export-option-card__icon mt-0.5 inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-md"
                    :class="exportMethod === option.value ? 'export-option-card__icon--active' : ''">
                    <component :is="option.icon" :size="16" />
                  </span>
                  <span class="min-w-0">
                    <span class="block text-sm font-semibold text-[var(--shell-text-primary)]">{{ option.label }}</span>
                    <span class="mt-0.5 block w-full truncate text-xs leading-5 text-[var(--shell-text-muted)]" :title="option.description">
                      {{ option.description }}
                    </span>
                  </span>
                </span>
              </label>
            </div>
          </section>

          <section class="space-y-2.5">
            <h4 class="text-xs font-semibold uppercase tracking-wider text-[var(--shell-text-muted)]">
              导出范围
            </h4>
            <div class="grid grid-cols-2 gap-3">
              <label
                v-for="option in rangeOptions" :key="option.value"
                class="export-option-card cursor-pointer px-4 py-2.5 transition-all"
                :class="exportMode === option.value ? 'export-option-card--active' : ''">
                <input v-model="exportMode" type="radio" :value="option.value" class="sr-only">
                <span
                  class="flex items-center gap-2 text-sm font-medium"
                  :class="exportMode === option.value ? 'text-[var(--shell-accent-text)]' : 'text-[var(--shell-text-secondary)]'">
                  <component :is="option.icon" :size="16" />
                  {{ option.label }}
                </span>
              </label>
            </div>
          </section>

          <section class="space-y-2">
            <label v-if="!isBrowserPrint" for="filename" class="block text-xs font-semibold uppercase tracking-wider text-[var(--shell-text-muted)]">
              文件名（可选）
            </label>
            <input
              v-if="!isBrowserPrint" id="filename" v-model="filename" type="text" :placeholder="filenamePlaceholder"
              class="export-dialog-input h-10 w-full px-3 text-sm outline-none transition">
            <div
              v-else
              class="export-dialog-notice px-4 py-3 text-xs leading-6">
              浏览器打印模式会打开系统打印对话框，文件名由打印对话框决定。
            </div>
          </section>
        </form>

        <ExportProgress
          v-else-if="isExporting"
          :method="exportMethod" :mode="exportMode" :progress="progress" @cancel="cancelExport" />

        <div v-else-if="exportResult" class="py-3 text-center">
          <div
            class="mx-auto mb-3 inline-flex h-12 w-12 items-center justify-center rounded-full"
            :class="exportResult.success ? 'export-result-badge--success' : 'export-result-badge--error'">
            <CheckCircle2 v-if="exportResult.success" :size="26" />
            <AlertCircle v-else :size="26" />
          </div>

          <h4 class="text-base font-semibold text-[var(--shell-text-primary)]">
            {{ exportResult.success ? successTitle : '导出失败' }}
          </h4>
          <p
            class="mx-auto mt-1.5 max-w-sm text-sm leading-6"
            :class="exportResult.success ? 'text-[var(--shell-text-muted)]' : 'text-[var(--shell-danger)]'">
            {{ exportResult.success ? successMessage : (exportResult.error || '未知错误') }}
          </p>

          <div
            v-if="exportResult.success"
            class="export-result-meta mt-4 px-4 py-3 text-left text-xs leading-6">
            <p v-if="exportResult.filename">
              文件名：{{ exportResult.filename }}
            </p>
            <p>页面数：{{ exportResult.pageCount || 0 }}</p>
            <p>耗时：{{ Math.round((exportResult.duration || 0) / 1000) }} 秒</p>
          </div>

          <PptxExportReport :report="pptxReport" />
        </div>
      </main>

      <footer class="export-dialog-footer flex items-center justify-end gap-2.5 px-6 py-4">
        <button
          v-if="!isExporting && !exportResult" type="button"
          class="export-dialog-btn-secondary h-9 px-4 text-sm font-semibold transition"
          @click="closeDialog">
          取消
        </button>
        <button
          v-if="!isExporting && !exportResult" type="button"
          class="export-dialog-btn-primary inline-flex h-9 items-center gap-2 px-4 text-sm font-semibold transition"
          @click="startExport">
          <Printer v-if="isBrowserPrint" :size="16" />
          <FileDown v-else :size="16" />
          {{ primaryActionLabel }}
        </button>
        <button
          v-if="exportResult" type="button"
          class="export-dialog-btn-primary inline-flex h-9 items-center gap-2 px-4 text-sm font-semibold transition"
          @click="resetDialog">
          <RotateCcw :size="16" />
          重新导出
        </button>
        <button
          v-if="exportResult" type="button"
          class="export-dialog-btn-secondary h-9 px-4 text-sm font-semibold transition"
          @click="closeDialog">
          关闭
        </button>
      </footer>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, watch, onMounted, onUnmounted } from 'vue'
import {
  AlertCircle,
  CheckCircle2,
  File as FileIcon,
  FileDown,
  FileText,
  Files,
  Printer,
  RotateCcw,
  X,
} from '@lucide/vue'
import type { ExportMethod } from '@/core/types/pdf-export'
import ExportProgress from './ExportProgress.vue'
import PptxExportReport from './PptxExportReport.vue'
import { isPptxExportResult, type DialogExportMethod, type DialogExportResult } from './export-dialog-types'
import { useExportRunner } from './useExportRunner'

interface Props {
  visible?: boolean
}

interface Emits {
  (e: 'update:visible', value: boolean): void
  (e: 'export-start'): void
  (e: 'export-complete', result: DialogExportResult): void
  (e: 'export-error', error: Error): void
}

const props = withDefaults(defineProps<Props>(), {
  visible: false
})

const emit = defineEmits<Emits>()

/** 生成方式选项，顺序即展示顺序，默认选中第一项。 */
const methodOptions = [
  {
    value: 'pptx-editable' as DialogExportMethod,
    label: 'HTML转PPTX',
    description: '可编辑的PPTX文件',
    icon: FileText,
  },
  {
    value: 'browser-print' as ExportMethod,
    label: '打印PDF',
    description: '浏览器打印生成PDF',
    icon: Printer,
  },
  {
    value: 'canvas-pdf' as ExportMethod,
    label: '截图PDF',
    description: '截图拼接文件',
    icon: FileText,
  },
]

/** 导出范围选项。 */
const rangeOptions = [
  {
    value: 'current' as const,
    label: '当前页面',
    icon: FileIcon,
  },
  {
    value: 'all' as const,
    label: '所有页面',
    icon: Files,
  },
]

const isVisible = ref(props.visible)
const exportMode = ref<'current' | 'all'>('current')
const exportMethod = ref<DialogExportMethod>('pptx-editable')
const filename = ref('')

const runner = useExportRunner({
  onStart: () => emit('export-start'),
  onComplete: result => emit('export-complete', result),
  onError: error => emit('export-error', error),
})
const { isExporting, exportResult, progress } = runner

const isBrowserPrint = computed(() => exportMethod.value === 'browser-print')
const isPptxEditable = computed(() => exportMethod.value === 'pptx-editable')

const primaryActionLabel = computed(() => {
  return isBrowserPrint.value ? '打开打印' : '开始导出'
})

const filenamePlaceholder = computed(() => {
  if (isPptxEditable.value) {
    return exportMode.value === 'all'
      ? '留空使用项目标题 + 本地时间，扩展名'
      : '留空使用页面标题 + 本地时间，扩展名'
  }

  return exportMode.value === 'all'
    ? '留空使用项目标题 + 本地时间'
    : '留空使用页面标题 + 本地时间'
})

const successTitle = computed(() => {
  return exportResult.value?.method === 'browser-print' ? '已打开打印对话框' : '导出成功'
})

const successMessage = computed(() => {
  const result = exportResult.value
  if (!result) {
    return ''
  }

  if (result.method === 'browser-print') {
    return result.message || `已准备 ${result.pageCount || 0} 个页面`
  }

  if (isPptxExportResult(result)) {
    return `已成功导出 ${result.pageCount || 0} 个页面，报告见下方明细`
  }

  return `已成功导出 ${result.pageCount || 0} 个页面`
})

/** PPTX 导出报告；其它方式没有报告，子组件据此不渲染。 */
const pptxReport = computed(() => {
  const result = exportResult.value
  return isPptxExportResult(result) ? result.report ?? null : null
})

watch(() => props.visible, (newValue) => {
  isVisible.value = newValue
})

watch(isVisible, (newValue) => {
  emit('update:visible', newValue)
})

/**
 * 关闭对话框；导出进行中不允许关闭，避免任务在后台继续而界面无反馈。
 */
function closeDialog(): void {
  if (isExporting.value) {
    return
  }

  isVisible.value = false
  resetDialog()
}

/**
 * 重置为表单态，保留用户已选的方式、范围与文件名。
 */
function resetDialog(): void {
  runner.resetRun()
}

/**
 * 按当前表单发起导出。
 */
function startExport(): void {
  void runner.startExport({
    method: exportMethod.value,
    mode: exportMode.value,
    filename: filename.value.trim() || undefined,
  })
}

/**
 * 取消当前导出；在飞的服务结果会被运行器判定为过期并丢弃。
 */
function cancelExport(): void {
  runner.cancelExport(exportMethod.value)
}

/**
 * 处理键盘事件。
 * @param event 键盘事件
 */
function handleKeydown(event: KeyboardEvent): void {
  if (event.key === 'Escape' && !isExporting.value) {
    closeDialog()
  }
}

onMounted(() => {
  document.addEventListener('keydown', handleKeydown)
})

onUnmounted(() => {
  document.removeEventListener('keydown', handleKeydown)
})

defineExpose({
  show: () => {
    isVisible.value = true
  },
  hide: () => {
    closeDialog()
  },
  reset: () => {
    resetDialog()
  }
})
</script>

<style scoped>
.export-dialog-backdrop {
  z-index: var(--shell-z-dialog, 400);
  background: var(--shell-backdrop, rgba(5, 7, 9, 0.68));
  backdrop-filter: blur(8px);
}

.export-dialog-card {
  border-radius: var(--shell-radius-lg, 14px);
  border: 1px solid var(--shell-border-strong, rgba(255, 255, 255, 0.16));
  background: var(--shell-surface, #161b26);
  color: var(--shell-text-primary, #f1f5f9);
  box-shadow: var(--shell-shadow-dialog, 0 28px 64px rgba(0, 0, 0, 0.65));
}

.export-dialog-header {
  border-bottom: 1px solid var(--shell-border, rgba(255, 255, 255, 0.09));
}

.export-dialog-close {
  color: var(--shell-text-muted, #94a3b8);
}

.export-dialog-close:hover:not(:disabled) {
  background: var(--shell-surface-hover, rgba(255, 255, 255, 0.08));
  color: var(--shell-text-primary, #f1f5f9);
}

.export-option-card {
  border-radius: var(--shell-radius-md, 10px);
  border: 1px solid var(--shell-border, rgba(255, 255, 255, 0.09));
  background: var(--shell-surface-elevated, #1c2333);
}

.export-option-card:hover {
  border-color: var(--shell-border-strong, rgba(255, 255, 255, 0.16));
  background: var(--shell-surface-hover, rgba(255, 255, 255, 0.08));
}

.export-option-card--active {
  border-color: var(--shell-accent, #6366f1);
  background: var(--shell-accent-soft, rgba(99, 102, 241, 0.18));
  box-shadow: 0 0 0 1px var(--shell-accent, #6366f1);
}

.export-option-card__icon {
  background: var(--shell-control-bg, rgba(255, 255, 255, 0.08));
  color: var(--shell-text-muted, #94a3b8);
}

.export-option-card__icon--active {
  background: var(--shell-accent, #6366f1);
  color: #ffffff;
}

.export-dialog-input {
  border-radius: var(--shell-radius-md, 10px);
  border: 1px solid var(--shell-border-strong, rgba(255, 255, 255, 0.16));
  background: var(--shell-bg-console, #0d1017);
  color: var(--shell-text-primary, #f1f5f9);
}

.export-dialog-input::placeholder {
  color: var(--shell-text-subtle, #64748b);
}

.export-dialog-input:focus {
  border-color: var(--shell-accent, #6366f1);
  box-shadow: 0 0 0 3px var(--shell-accent-soft, rgba(99, 102, 241, 0.18));
}

.export-dialog-notice {
  border-radius: var(--shell-radius-md, 10px);
  border: 1px solid var(--shell-warning-border, rgba(251, 191, 36, 0.38));
  background: var(--shell-warning-soft, rgba(245, 158, 11, 0.16));
  color: var(--shell-warning, #fbbf24);
}

.export-result-badge--success {
  background: var(--shell-success-soft, rgba(16, 185, 129, 0.16));
  color: var(--shell-success, #34d399);
}

.export-result-badge--error {
  background: var(--shell-danger-soft, rgba(239, 68, 68, 0.16));
  color: var(--shell-danger, #f87171);
}

.export-result-meta {
  border-radius: var(--shell-radius-md, 10px);
  border: 1px solid var(--shell-border, rgba(255, 255, 255, 0.09));
  background: var(--shell-surface-elevated, #1c2333);
  color: var(--shell-text-secondary, #cbd5e1);
}

.export-dialog-footer {
  border-top: 1px solid var(--shell-border, rgba(255, 255, 255, 0.09));
  background: var(--shell-surface-subtle, rgba(16, 20, 29, 0.6));
}

.export-dialog-btn-secondary {
  border-radius: var(--shell-radius-md, 10px);
  border: 1px solid var(--shell-border-strong, rgba(255, 255, 255, 0.16));
  background: var(--shell-surface-elevated, #1c2333);
  color: var(--shell-text-secondary, #cbd5e1);
}

.export-dialog-btn-secondary:hover {
  background: var(--shell-surface-hover, rgba(255, 255, 255, 0.08));
  color: var(--shell-text-primary, #f1f5f9);
}

.export-dialog-btn-primary {
  border-radius: var(--shell-radius-md, 10px);
  border: 1px solid transparent;
  background: var(--shell-accent, #6366f1);
  color: #ffffff;
}

.export-dialog-btn-primary:hover {
  background: var(--shell-accent-hover, #4f46e5);
}
</style>
