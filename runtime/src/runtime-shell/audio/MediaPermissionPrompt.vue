<!-- 文件功能：在当前 Runtime frame 提供媒体许可的本地用户手势，演讲者或 Editor 父窗口不能代点解锁。 -->
<script setup lang="ts">
import { computed } from 'vue'
import { Volume2 } from '@lucide/vue'
import { runtimeAudioBus } from '@/core/audio/runtime-audio-bus'
import { useRuntimeExecutionPolicy } from '@/core/execution/execution-scope'

const execution = useRuntimeExecutionPolicy()
const visible = computed(() => execution.value.allowMediaPlayback && runtimeAudioBus.state.value.blocked > 0)

/** 用户点击在当前 frame 同步发起原生 play；成功与否仍以浏览器 Promise 为准。 */
function retry(): void {
  void runtimeAudioBus.retryBlocked()
}
</script>
<template>
  <aside v-if="visible" class="media-permission" role="alert">
    <span class="media-permission__icon" aria-hidden="true">
      <Volume2 :size="15" />
    </span>
    <span class="media-permission__text">媒体播放受阻，请在此窗口允许播放。</span>
    <button type="button" class="media-permission__button" @click="retry">允许播放</button>
  </aside>
</template>
<style scoped>
.media-permission {
  position: fixed;
  top: 16px;
  left: 50%;
  z-index: var(--shell-z-toast, 500);
  transform: translateX(-50%);
  display: flex;
  align-items: center;
  gap: 10px;
  max-width: min(560px, calc(100vw - 32px));
  padding: 8px 10px 8px 14px;
  border: 1px solid var(--shell-accent-border, rgba(129, 140, 248, 0.5));
  border-radius: var(--shell-radius-pill, 9999px);
  background: var(--shell-surface-glass-strong, rgba(16, 20, 29, 0.92));
  color: var(--shell-text-primary, #f1f5f9);
  box-shadow: var(--shell-shadow-float, 0 14px 36px rgba(0, 0, 0, 0.45));
  backdrop-filter: blur(14px);
  font-size: 13px;
}

.media-permission__icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  color: var(--shell-accent-text, #a5b4fc);
  flex-shrink: 0;
}

.media-permission__text {
  line-height: 1.4;
}

.media-permission__button {
  height: var(--shell-control-sm, 28px);
  padding: 0 12px;
  border: 1px solid transparent;
  border-radius: var(--shell-radius-pill, 9999px);
  background: var(--shell-accent, #6366f1);
  color: #ffffff;
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
  white-space: nowrap;
  transition: background-color 150ms ease;
}

.media-permission__button:hover {
  background: var(--shell-accent-hover, #4f46e5);
}

.media-permission__button:focus-visible {
  outline: 2px solid var(--shell-accent-text, #a5b4fc);
  outline-offset: 2px;
}
</style>
