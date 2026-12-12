<!--
  文件用途：快捷键速查弹层，向预览和全屏放映用户直观展示可用的键盘操作。
-->

<template>
  <div
    v-if="visible"
    class="shortcuts-backdrop"
    data-testid="keyboard-shortcuts-modal"
    role="dialog"
    aria-modal="true"
    aria-labelledby="keyboard-shortcuts-title"
    @click.self="emit('close')"
  >
    <div class="shortcuts-card">
      <header class="shortcuts-card__header">
        <div>
          <h2 id="keyboard-shortcuts-title" class="shortcuts-card__title">键盘快捷键</h2>
          <p class="shortcuts-card__subtitle">在画布区域按下对应按键即可快速操作</p>
        </div>
        <button
          type="button"
          class="shortcuts-card__close"
          aria-label="关闭快捷键面板"
          @click="emit('close')"
        >
          <X :size="16" />
        </button>
      </header>

      <ul class="shortcuts-list">
        <li v-for="item in SHORTCUT_ITEMS" :key="item.label" class="shortcuts-list__row">
          <span class="shortcuts-list__label">{{ item.label }}</span>
          <span class="shortcuts-list__keys">
            <kbd v-for="key in item.keys" :key="key" class="shortcuts-kbd">{{ key }}</kbd>
          </span>
        </li>
      </ul>
    </div>
  </div>
</template>

<script setup lang="ts">
import { X } from '@lucide/vue'

defineProps<{
  visible: boolean
}>()

const emit = defineEmits<{
  close: []
}>()

const SHORTCUT_ITEMS = [
  { label: '下一页', keys: ['→', '↓', 'Space'] },
  { label: '上一页', keys: ['←', '↑'] },
  { label: '首页 / 末页', keys: ['Home', 'End'] },
  { label: '快速跳页', keys: ['0-9'] },
  { label: '进入全屏放映', keys: ['F'] },
  { label: '卡片总览', keys: ['O'] },
  { label: '双屏演讲模式', keys: ['Shift', 'P'] },
  { label: '静音 / 取消静音（放映中）', keys: ['M'] },
  { label: '快捷键帮助', keys: ['?'] },
] as const
</script>

<style scoped>
.shortcuts-backdrop {
  position: fixed;
  inset: 0;
  z-index: var(--shell-z-dialog, 400);
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 24px;
  background: var(--shell-backdrop, rgba(5, 7, 9, 0.68));
  backdrop-filter: blur(8px);
}

.shortcuts-card {
  width: min(440px, 100%);
  border-radius: var(--shell-radius-lg, 14px);
  border: 1px solid var(--shell-border-strong, rgba(255, 255, 255, 0.16));
  background: var(--shell-surface, #161b26);
  color: var(--shell-text-primary, #f1f5f9);
  box-shadow: var(--shell-shadow-dialog, 0 28px 64px rgba(0, 0, 0, 0.65));
  overflow: hidden;
}

.shortcuts-card__header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  padding: 18px 20px 14px;
  border-bottom: 1px solid var(--shell-border, rgba(255, 255, 255, 0.09));
}

.shortcuts-card__title {
  margin: 0;
  font-size: 16px;
  font-weight: 700;
  color: var(--shell-text-primary, #f1f5f9);
}

.shortcuts-card__subtitle {
  margin: 4px 0 0;
  font-size: 12px;
  color: var(--shell-text-muted, #94a3b8);
}

.shortcuts-card__close {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: var(--shell-control-sm, 28px);
  height: var(--shell-control-sm, 28px);
  border: 0;
  border-radius: var(--shell-radius-sm, 6px);
  background: transparent;
  color: var(--shell-text-muted, #94a3b8);
  cursor: pointer;
  transition: background-color 150ms ease, color 150ms ease;
}

.shortcuts-card__close:hover {
  background: var(--shell-surface-hover, rgba(255, 255, 255, 0.08));
  color: var(--shell-text-primary, #f1f5f9);
}

.shortcuts-list {
  list-style: none;
  margin: 0;
  padding: 12px 20px 18px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.shortcuts-list__row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  font-size: 13px;
}

.shortcuts-list__label {
  color: var(--shell-text-secondary, #cbd5e1);
}

.shortcuts-list__keys {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  flex-shrink: 0;
}

.shortcuts-kbd {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 24px;
  height: 22px;
  padding: 0 6px;
  border-radius: var(--shell-radius-sm, 6px);
  border: 1px solid var(--shell-border-strong, rgba(255, 255, 255, 0.16));
  background: var(--shell-surface-elevated, #1c2333);
  color: var(--shell-text-primary, #f1f5f9);
  font-family: var(--tw-font-code, monospace);
  font-size: 11px;
  font-weight: 600;
}
</style>
