<!-- 文件用途：提供 Runtime 壳层私有的暗色舞台路由兜底页面，避免依赖本地示例页面。 -->
<template>
  <section class="not-found-page">
    <div class="not-found-page__panel">
      <p class="not-found-page__code">404</p>
      <h1 class="not-found-page__title">页面未找到</h1>
      <p class="not-found-page__description">
        当前路由没有匹配的页面组件，请检查路由配置或预览产物清单。
      </p>
      <button class="not-found-page__button" type="button" @click="goHome">
        返回首页
      </button>
    </div>
  </section>
</template>

<script setup lang="ts">
import { useRouter } from 'vue-router'

const router = useRouter()

/**
 * 返回 Runtime 根路由。
 * @returns 无返回值
 */
function goHome(): void {
  router.push('/')
}
</script>

<style scoped>
.not-found-page {
  display: flex;
  width: 100%;
  height: 100%;
  align-items: center;
  justify-content: center;
  background: var(--shell-bg-stage, #11141b);
  color: var(--shell-text-primary, #f1f5f9);
}

.not-found-page__panel {
  width: min(480px, calc(100% - 48px));
  padding: 36px 28px;
  border-radius: var(--shell-radius-lg, 14px);
  border: 1px solid var(--shell-border, rgba(255, 255, 255, 0.09));
  background: var(--shell-surface, #161b26);
  box-shadow: var(--shell-shadow-dialog, 0 28px 64px rgba(0, 0, 0, 0.65));
  text-align: center;
}

.not-found-page__code {
  margin: 0;
  font-size: 64px;
  font-weight: 800;
  line-height: 1;
  color: var(--shell-accent-text, #a5b4fc);
  letter-spacing: -0.02em;
}

.not-found-page__title {
  margin: 18px 0 10px;
  font-size: 24px;
  font-weight: 700;
  line-height: 1.3;
  color: var(--shell-text-primary, #f1f5f9);
}

.not-found-page__description {
  margin: 0 auto 24px;
  max-width: 380px;
  font-size: 14px;
  line-height: 1.65;
  color: var(--shell-text-muted, #94a3b8);
}

.not-found-page__button {
  min-width: 132px;
  height: var(--shell-control-lg, 36px);
  padding: 0 20px;
  border: 1px solid transparent;
  border-radius: var(--shell-radius-md, 10px);
  background: var(--shell-accent, #6366f1);
  color: #ffffff;
  font-size: 14px;
  font-weight: 600;
  cursor: pointer;
  transition: background-color 150ms ease;
}

.not-found-page__button:hover {
  background: var(--shell-accent-hover, #4f46e5);
}
</style>
