<!--
  文件用途：导出面板首次按需加载与失败重试时的暗色占位模态框（不静态引入 ExportDialog 或任何导出服务）。
-->

<template>
  <div
    class="export-dialog-loading-backdrop"
    role="dialog"
    aria-modal="true"
    aria-labelledby="export-dialog-loading-title"
    @click.self="emit('close')"
  >
    <div class="export-dialog-loading-card">
      <template v-if="loadState === 'error'">
        <h3 id="export-dialog-loading-title" class="export-dialog-loading-title">
          导出面板加载失败
        </h3>
        <p class="export-dialog-loading-message export-dialog-loading-message--error">
          {{ loadError || '请检查网络连接后重试' }}
        </p>
        <div class="export-dialog-loading-actions">
          <button type="button" class="export-dialog-btn export-dialog-btn--secondary" @click="emit('close')">
            关闭
          </button>
          <button type="button" class="export-dialog-btn export-dialog-btn--primary" @click="emit('retry')">
            重试
          </button>
        </div>
      </template>
      <template v-else>
        <div class="export-dialog-loading-spinner" aria-hidden="true"></div>
        <h3 id="export-dialog-loading-title" class="export-dialog-loading-title">
          正在加载导出面板...
        </h3>
        <p class="export-dialog-loading-message">
          首次打开需要加载导出组件，请稍候
        </p>
        <div class="export-dialog-loading-actions">
          <button type="button" class="export-dialog-btn export-dialog-btn--secondary" @click="emit('close')">
            取消
          </button>
        </div>
      </template>
    </div>
  </div>
</template>

<script setup lang="ts">
defineProps<{
  loadState: 'idle' | 'loading' | 'ready' | 'error'
  loadError: string
}>()

const emit = defineEmits<{
  close: []
  retry: []
}>()
</script>

<style scoped>
.export-dialog-loading-backdrop {
  position: fixed;
  inset: 0;
  z-index: var(--shell-z-dialog, 400);
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 1.5rem;
  background: var(--shell-backdrop, rgba(5, 7, 9, 0.68));
  backdrop-filter: blur(8px);
}

.export-dialog-loading-card {
  width: 100%;
  max-width: 380px;
  padding: 1.75rem 1.5rem;
  border-radius: var(--shell-radius-lg, 14px);
  border: 1px solid var(--shell-border-strong, rgba(255, 255, 255, 0.16));
  background: var(--shell-surface, #161b26);
  color: var(--shell-text-primary, #f1f5f9);
  text-align: center;
  box-shadow: var(--shell-shadow-dialog, 0 28px 64px rgba(0, 0, 0, 0.65));
}

.export-dialog-loading-spinner {
  width: 34px;
  height: 34px;
  margin: 0 auto 1rem;
  border: 3px solid var(--shell-control-bg, rgba(255, 255, 255, 0.08));
  border-top-color: var(--shell-accent-text, #a5b4fc);
  border-radius: 9999px;
  animation: export-dialog-spin 0.8s linear infinite;
}

@keyframes export-dialog-spin {
  to {
    transform: rotate(360deg);
  }
}

.export-dialog-loading-title {
  margin: 0;
  font-size: 1rem;
  font-weight: 600;
  color: var(--shell-text-primary, #f1f5f9);
}

.export-dialog-loading-message {
  margin: 0.5rem 0 0;
  font-size: 0.875rem;
  line-height: 1.5;
  color: var(--shell-text-muted, #94a3b8);
}

.export-dialog-loading-message--error {
  color: var(--shell-danger, #f87171);
}

.export-dialog-loading-actions {
  margin-top: 1.25rem;
  display: flex;
  justify-content: center;
  gap: 0.75rem;
}

.export-dialog-btn {
  height: var(--shell-control-lg, 36px);
  padding: 0 1rem;
  border-radius: var(--shell-radius-md, 10px);
  font-size: 0.875rem;
  font-weight: 600;
  cursor: pointer;
  border: 1px solid transparent;
  transition: background-color 150ms ease, border-color 150ms ease;
}

.export-dialog-btn--secondary {
  background: var(--shell-surface-elevated, #1c2333);
  color: var(--shell-text-secondary, #cbd5e1);
  border-color: var(--shell-border-strong, rgba(255, 255, 255, 0.16));
}

.export-dialog-btn--secondary:hover {
  background: var(--shell-surface-hover, rgba(255, 255, 255, 0.08));
}

.export-dialog-btn--primary {
  background: var(--shell-accent, #6366f1);
  color: #ffffff;
}

.export-dialog-btn--primary:hover {
  background: var(--shell-accent-hover, #4f46e5);
}
</style>
