<!-- 文件功能：展示观众原子状态，提供暗色底部通栏的开始、停止、保持、释放和失败重试控件，不计算第二份播放进度。 -->
<template>
  <section class="presenter-playback-panel">
    <div class="presenter-playback-panel__transport">
      <button
        type="button"
        class="presenter-playback-panel__icon-button"
        aria-label="上一页"
        :disabled="!displayAvailable || !canGoPrevious"
        @click="emit('previous')"
      >
        <ChevronLeft :size="15" />
      </button>
      <button
        type="button"
        class="presenter-playback-panel__button"
        data-testid="presenter-playback-hold"
        :disabled="!displayAvailable || !active"
        @click="emit('command', playback?.held ? 'release' : 'hold')"
      >
        {{ playback?.held ? '释放当前页' : '保持当前页' }}
      </button>
      <button
        type="button"
        class="presenter-playback-panel__icon-button"
        aria-label="下一页"
        :disabled="!displayAvailable || !canGoNext"
        @click="emit('next')"
      >
        <ChevronRight :size="15" />
      </button>
      <span class="presenter-playback-panel__page">{{ pageLabel }}</span>
      <strong class="presenter-playback-panel__state" data-testid="presenter-playback-state">{{ stateLabel }}</strong>
    </div>
    <p v-if="playback?.issue" class="presenter-playback-panel__notice" role="status">{{ playback.issue.message }}</p>
    <p v-if="playback?.phase === 'blocked'" class="presenter-playback-panel__notice">请在观众窗口点击允许播放；控制台无法代替该窗口授予媒体许可。</p>
    <div v-if="displayAvailable" class="presenter-playback-panel__actions">
      <button
        v-if="!playback || ['stopped', 'ended'].includes(playback.phase)"
        type="button"
        data-testid="presenter-playback-primary"
        class="presenter-playback-panel__button presenter-playback-panel__button--primary"
        @click="emit('command', 'start')"
      >
        开始放映
      </button>
      <button
        v-if="playback?.phase === 'failed'"
        type="button"
        class="presenter-playback-panel__button presenter-playback-panel__button--primary"
        @click="emit('command', 'retry')"
      >
        重试失败页
      </button>
      <button
        v-if="active || playback?.phase === 'failed'"
        type="button"
        data-testid="presenter-playback-stop"
        class="presenter-playback-panel__button presenter-playback-panel__button--danger"
        @click="emit('command', 'stop')"
      >
        停止
      </button>
    </div>
  </section>
</template>
<script setup lang="ts">
import { computed } from 'vue'
import { ChevronLeft, ChevronRight } from '@lucide/vue'
import type { PresenterStateMessage, PresenterSyncIntentAction } from './presenter-sync-protocol'
const props = defineProps<{ playback: PresenterStateMessage | null; displayAvailable: boolean; canGoPrevious: boolean; canGoNext: boolean; pageLabel: string }>()
const emit = defineEmits<{ command: [action: PresenterSyncIntentAction]; previous: []; next: [] }>()
const active = computed(() => Boolean(props.playback && ['preparing', 'playing', 'blocked'].includes(props.playback.phase)))
const stateLabel = computed(() => {
  if (!props.displayAvailable) return '等待观众窗口全屏'
  if (props.playback?.held) return '保持当前页，页内播放继续'
  return ({ stopped: '未开始', preparing: '准备中', playing: '放映中', blocked: '受阻', failed: '失败', ended: '已结束', closed: '观众窗口已关闭' } as const)[props.playback?.phase ?? 'stopped']
})
</script>
<style scoped>
.presenter-playback-panel {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 0.5rem 0.75rem;
  min-height: 2.5rem;
  border: 1px solid var(--shell-border, rgba(255, 255, 255, 0.09));
  border-radius: var(--shell-radius-md, 10px);
  padding: 0.375rem 0.625rem;
  background: var(--shell-bg-console, #0d1017);
}

.presenter-playback-panel__transport {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 0.375rem;
  min-width: 0;
}

.presenter-playback-panel__page {
  padding: 0 0.375rem;
  color: var(--shell-text-muted, #94a3b8);
  font-size: 0.75rem;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
}

.presenter-playback-panel__state {
  color: var(--shell-text-primary, #f1f5f9);
  font-size: 0.75rem;
  font-weight: 600;
}

.presenter-playback-panel__notice {
  margin: 0;
  font-size: 0.75rem;
  color: var(--shell-warning, #fbbf24);
}

.presenter-playback-panel__actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 0.375rem;
}

.presenter-playback-panel__button,
.presenter-playback-panel__icon-button {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  height: var(--shell-control-md, 32px);
  border: 1px solid var(--shell-border-strong, rgba(255, 255, 255, 0.16));
  border-radius: var(--shell-radius-sm, 6px);
  padding: 0 0.6875rem;
  color: var(--shell-text-secondary, #cbd5e1);
  background: var(--shell-surface-elevated, #1c2333);
  font-size: 0.75rem;
  font-weight: 600;
  cursor: pointer;
  transition: background-color 150ms ease, border-color 150ms ease, color 150ms ease;
}

.presenter-playback-panel__icon-button {
  width: var(--shell-control-md, 32px);
  padding: 0;
}

.presenter-playback-panel__button:hover:not(:disabled),
.presenter-playback-panel__icon-button:hover:not(:disabled) {
  background: var(--shell-surface-hover, rgba(255, 255, 255, 0.08));
  color: var(--shell-text-primary, #f1f5f9);
}

.presenter-playback-panel__button:disabled,
.presenter-playback-panel__icon-button:disabled {
  cursor: not-allowed;
  opacity: 0.36;
}

.presenter-playback-panel__button--primary {
  border-color: var(--shell-accent-border, rgba(129, 140, 248, 0.5));
  color: #ffffff;
  background: var(--shell-accent, #6366f1);
}

.presenter-playback-panel__button--primary:hover:not(:disabled) {
  background: var(--shell-accent-hover, #4f46e5);
}

.presenter-playback-panel__button--danger {
  border-color: var(--shell-danger-border, rgba(248, 113, 113, 0.42));
  color: var(--shell-danger, #f87171);
  background: var(--shell-danger-soft, rgba(239, 68, 68, 0.16));
}

.presenter-playback-panel__button--danger:hover:not(:disabled) {
  background: var(--shell-danger-hover, rgba(239, 68, 68, 0.24));
  color: var(--shell-danger-hover-text, #fecaca);
}
</style>
