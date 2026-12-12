<!-- 文件功能：作为后台应用根组件，承载路由视图出口与全局确认弹窗宿主。 -->
<template>
  <RouterView />
  <UiConfirmHost />
</template>

<script setup lang="ts">
import { RouterView } from 'vue-router'
import { onMounted, onUnmounted, watch } from 'vue'
import { useQueryClient } from '@tanstack/vue-query'
import { useAuthStore } from '@/stores/auth'
import { fetchMe } from '@/api/auth'
import { clearAllPreviewRenewTimers } from '@/composables/useRuntimePreviewRecovery'

import UiConfirmHost from '@/components/ui/dialog/UiConfirmHost.vue'
const auth = useAuthStore()
const queryClient = useQueryClient()

/** 退出或在同一浏览器切换账号时，禁止将此前的查询结果交给新用户。 */
watch(() => auth.user?.id, (uid, old) => {
  if (old && old !== uid) {
    clearAllPreviewRenewTimers()
    queryClient.clear()
  }
}, { flush: 'sync' })

/** 其他标签页可能切换登录 Cookie，重新聚焦时主动检测。 */
async function checkAccount() {
  const current = auth.user?.id
  if (!current) return
  const actual = await fetchMe().catch(() => null)
  if (actual && current !== actual.id && auth.user?.id === current) {
    clearAllPreviewRenewTimers()
    queryClient.clear()
    window.location.replace('/')
  }
}
onMounted(() => window.addEventListener('focus', checkAccount))
onUnmounted(() => window.removeEventListener('focus', checkAccount))
</script>
