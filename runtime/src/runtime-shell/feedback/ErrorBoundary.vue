<!--
  文件用途：捕获子组件渲染错误，防止整个应用崩溃，并提供暗色电影院风格错误提示与可折叠技术详情。
-->
<template>
  <div v-if="hasError" class="error-boundary" role="alert">
    <div class="error-boundary__card">
      <div class="error-boundary__icon">
        <AlertCircle :size="36" />
      </div>
      <h2 class="error-boundary__title">页面渲染出错</h2>
      <p class="error-boundary__subtitle">
        当前页面组件在渲染过程中发生异常，可尝试重新渲染或切换到其他页面。
      </p>
      <div class="error-boundary__actions">
        <button type="button" class="error-boundary__retry" @click="resetError">
          重试渲染
        </button>
      </div>
      <details v-if="errorMessage" class="error-boundary__details">
        <summary>查看技术详情</summary>
        <pre class="error-boundary__stack">{{ errorMessage }}</pre>
      </details>
    </div>
  </div>
  <slot v-else></slot>
</template>

<script setup lang="ts">
/**
 * ErrorBoundary 错误边界组件
 * 捕获子树中未处理的异常，展示回退 UI，并支持路由切换时自动恢复
 */
import { ref, onErrorCaptured, watch } from 'vue'
import { AlertCircle } from '@lucide/vue'
import { useRoute } from 'vue-router'
import { reportRuntimeClientError } from '@/core/utils/client-logger'

const hasError = ref(false)
const errorMessage = ref('')
const route = useRoute()

// 捕获后代组件的错误
onErrorCaptured((err: unknown, instance, info) => {
  hasError.value = true
  errorMessage.value = err instanceof Error ? `${err.name}: ${err.message}\n${err.stack}` : String(err)
  reportRuntimeClientError(err, { message: 'ErrorBoundary捕获到错误。', component: 'ErrorBoundary', context: { info } })

  // 返回 false 阻止错误继续向上传递（避免引发全局崩溃）
  return false
})

/**
 * 手动重置错误状态
 */
const resetError = () => {
  hasError.value = false
  errorMessage.value = ''
}

// 监听路由改变。如果切换到了其他页面，自动重置错误状态以便尝试正常渲染
watch(
  () => route.path,
  () => {
    if (hasError.value) {
      resetError()
    }
  }
)
</script>

<style scoped>
.error-boundary {
  width: 100%;
  height: 100%;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 32px;
  background: var(--shell-bg-stage, #11141b);
  color: var(--shell-text-primary, #f1f5f9);
  animation: fadeIn 0.24s ease-out;
}

.error-boundary__card {
  width: min(560px, 100%);
  padding: 28px;
  border-radius: var(--shell-radius-lg, 14px);
  border: 1px solid var(--shell-danger-border, rgba(248, 113, 113, 0.42));
  background: var(--shell-surface, #161b26);
  box-shadow: var(--shell-shadow-dialog, 0 28px 64px rgba(0, 0, 0, 0.65));
  text-align: center;
}

.error-boundary__icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 60px;
  height: 60px;
  margin-bottom: 16px;
  border-radius: 9999px;
  background: var(--shell-danger-soft, rgba(239, 68, 68, 0.16));
  color: var(--shell-danger, #f87171);
}

.error-boundary__title {
  margin: 0;
  font-size: 20px;
  font-weight: 700;
  color: var(--shell-text-primary, #f1f5f9);
}

.error-boundary__subtitle {
  margin: 8px auto 20px;
  max-width: 420px;
  font-size: 14px;
  line-height: 1.6;
  color: var(--shell-text-muted, #94a3b8);
}

.error-boundary__actions {
  display: flex;
  justify-content: center;
}

.error-boundary__retry {
  height: var(--shell-control-lg, 36px);
  padding: 0 18px;
  border: 1px solid transparent;
  border-radius: var(--shell-radius-md, 10px);
  background: var(--shell-accent, #6366f1);
  color: #ffffff;
  font-size: 14px;
  font-weight: 600;
  cursor: pointer;
  transition: background-color 150ms ease;
}

.error-boundary__retry:hover {
  background: var(--shell-accent-hover, #4f46e5);
}

.error-boundary__details {
  margin-top: 20px;
  text-align: left;
  border-top: 1px solid var(--shell-border, rgba(255, 255, 255, 0.09));
  padding-top: 14px;
}

.error-boundary__details summary {
  cursor: pointer;
  font-size: 13px;
  font-weight: 500;
  color: var(--shell-text-secondary, #cbd5e1);
}

.error-boundary__stack {
  margin: 10px 0 0;
  padding: 12px;
  border-radius: var(--shell-radius-sm, 6px);
  border: 1px solid var(--shell-border, rgba(255, 255, 255, 0.09));
  background: var(--shell-code-bg, rgba(9, 11, 16, 0.72));
  color: var(--shell-danger, #f87171);
  font-family: var(--tw-font-code, monospace);
  font-size: 12px;
  line-height: 1.5;
  white-space: pre-wrap;
  overflow: auto;
  max-height: 220px;
}

@keyframes fadeIn {
  from {
    opacity: 0;
    transform: translateY(-6px);
  }

  to {
    opacity: 1;
    transform: translateY(0);
  }
}
</style>
