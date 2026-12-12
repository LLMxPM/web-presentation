<!--
  文件用途：全局 Toast 容器（ToastContainer.vue）
  主要功能：
  - 使用 Teleport 将轻量提示消息渲染到 body 顶层，避免受到页面布局影响
  - 支持多条消息堆叠与进入/离开过渡动画
  - 按消息类型展示暗色电影院磨砂提示风格
-->
<template>
  <teleport to="body">
    <div class="shell-toast-container pointer-events-none">
      <transition-group name="toast-fade" tag="div" class="shell-toast-list">
        <div
          v-for="t in store.list"
          :key="t.id"
          class="shell-toast pointer-events-auto"
          :class="toastClass(t.type)"
        >
          <div class="shell-toast__content">
            <p class="shell-toast__message" :class="textClass(t.type)">{{ t.message }}</p>
          </div>
          <button type="button" class="shell-toast__close" aria-label="关闭提示" @click="removeToast(t.id)">
            <X :size="14" />
          </button>
        </div>
      </transition-group>
    </div>
  </teleport>
</template>

<script setup lang="ts">
import { X } from '@lucide/vue'
import { useToast, ToastType } from '@/core/composables/useToast'

/**
 * 容器：渲染全局 toast 列表
 * - 从 useToast 获取 store 与 remove 方法
 */
const { store, removeToast } = useToast()

/**
 * 根据消息类型提供对应的暗色容器样式类。
 * @param type 消息类型
 */
function toastClass(type: ToastType): string {
  switch (type) {
    case 'success':
      return 'shell-toast--success'
    case 'error':
      return 'shell-toast--error'
    case 'warning':
      return 'shell-toast--warning'
    default:
      return 'shell-toast--info'
  }
}

/**
 * 根据消息类型提供对应的文字强调样式类。
 * @param type 消息类型
 */
function textClass(type: ToastType): string {
  switch (type) {
    case 'success':
      return 'shell-toast__message--success'
    case 'error':
      return 'shell-toast__message--error'
    case 'warning':
      return 'shell-toast__message--warning'
    default:
      return 'shell-toast__message--info'
  }
}
</script>

<style scoped>
.shell-toast-container {
  position: fixed;
  top: 16px;
  left: 50%;
  transform: translateX(-50%);
  z-index: var(--shell-z-toast, 500);
  width: min(420px, calc(100vw - 32px));
}

.shell-toast-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.shell-toast {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 10px 12px;
  border-radius: var(--shell-radius-md, 10px);
  border: 1px solid var(--shell-border-strong, rgba(255, 255, 255, 0.16));
  background: var(--shell-surface-glass-strong, rgba(16, 20, 29, 0.92));
  box-shadow: var(--shell-shadow-float, 0 14px 36px rgba(0, 0, 0, 0.45));
  backdrop-filter: blur(14px);
}

.shell-toast--success {
  border-color: var(--shell-success-border, rgba(52, 211, 153, 0.38));
}

.shell-toast--error {
  border-color: var(--shell-danger-border, rgba(248, 113, 113, 0.42));
}

.shell-toast--warning {
  border-color: var(--shell-warning-border, rgba(251, 191, 36, 0.38));
}

.shell-toast--info {
  border-color: var(--shell-info-border, rgba(129, 140, 248, 0.38));
}

.shell-toast__content {
  flex: 1;
  min-width: 0;
}

.shell-toast__message {
  margin: 0;
  font-size: 13px;
  line-height: 1.4;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  color: var(--shell-text-primary, #f1f5f9);
}

.shell-toast__message--success {
  color: var(--shell-success, #34d399);
}

.shell-toast__message--error {
  color: var(--shell-danger, #f87171);
}

.shell-toast__message--warning {
  color: var(--shell-warning, #fbbf24);
}

.shell-toast__message--info {
  color: var(--shell-text-primary, #f1f5f9);
}

.shell-toast__close {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 24px;
  height: 24px;
  border: 0;
  border-radius: var(--shell-radius-sm, 6px);
  background: transparent;
  color: var(--shell-text-muted, #94a3b8);
  cursor: pointer;
  flex-shrink: 0;
  transition: background-color 150ms ease, color 150ms ease;
}

.shell-toast__close:hover {
  background: var(--shell-surface-hover, rgba(255, 255, 255, 0.08));
  color: var(--shell-text-primary, #f1f5f9);
}

.toast-fade-enter-active,
.toast-fade-leave-active {
  transition: opacity 0.2s ease-in-out, transform 0.2s ease-in-out;
}

.toast-fade-enter-from,
.toast-fade-leave-to {
  opacity: 0;
  transform: translateY(-6px);
}
</style>