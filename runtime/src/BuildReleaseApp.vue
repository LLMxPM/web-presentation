<!-- 文件用途：Backend build release 构建态根组件，承载项目路由视图、主题样式及反馈与媒体许可提示。 -->
<template>
  <div id="app" :class="themeClass">
    <router-view />
    <ToastContainer />
    <MediaPermissionPrompt />
  </div>
</template>

<script setup lang="ts">
import { onBeforeUnmount, onMounted, watch } from 'vue'
import { useTheme } from '@runtime-kit/public/composables/theme/useTheme.v1'
import { useShellTheme } from '@/core/composables/useShellTheme'
import ToastContainer from '@/runtime-shell/feedback/ToastContainer.vue'
import MediaPermissionPrompt from '@/runtime-shell/audio/MediaPermissionPrompt.vue'
import { installRuntimeAudioBusLifecycle } from '@/core/audio/runtime-audio-bus'

useShellTheme()
const { themeClass, themeStyles } = useTheme()
let disposeAudio: (() => void) | undefined

onBeforeUnmount(() => {
  disposeAudio?.()
})

/**
 * 将主题变量同步到文档根节点，供页面内容和演示外壳共享。
 */
function applyThemeToRoot(): void {
  const styles = themeStyles.value
  if (!styles || !document.documentElement) {
    return
  }

  Object.entries(styles).forEach(([key, value]) => {
    if (key.startsWith('--theme-')) {
      document.documentElement.style.setProperty(key, value as string)
    }
  })
}

watch(
  () => themeStyles.value,
  () => {
    applyThemeToRoot()
  },
  { immediate: true, deep: true },
)

onMounted(() => {
  disposeAudio = installRuntimeAudioBusLifecycle()
  applyThemeToRoot()
})
</script>

<style>
#app {
  height: 100vh;
  overflow: hidden;
}
</style>
