/**
 * 文件功能：维护当前用户的待处理工作空间邀请数量，并在空间事件变化时自动同步。
 */
import { onMounted, onUnmounted, ref } from 'vue'

import { membership } from '@/api/membership'

const incomingInvitationsCount = ref(0)
let activeListeners = 0
let inFlightRequest: Promise<number> | null = null

/**
 * 拉取个人待处理工作空间邀请总数；失败时静默保持当前值，避免阻断入口与顶栏渲染。
 */
export async function refreshIncomingInvitationsCount(): Promise<number> {
  if (inFlightRequest) {
    return inFlightRequest
  }

  inFlightRequest = (async () => {
    try {
      const response = await membership.incoming(1)
      const total = typeof response?.total === 'number' ? response.total : 0
      incomingInvitationsCount.value = total
      return total
    } catch {
      return incomingInvitationsCount.value
    } finally {
      inFlightRequest = null
    }
  })()

  return inFlightRequest
}

/**
 * 在事件回调中触发异步刷新，忽略返回值。
 */
function handleWorkspaceMembershipChanged(): void {
  void refreshIncomingInvitationsCount()
}

/**
 * 订阅并返回响应式的待处理工作空间邀请数；在挂载时自动拉取并在组件卸载时清理事件监听。
 */
export function useIncomingInvitationsCount() {
  onMounted(() => {
    if (activeListeners === 0) {
      window.addEventListener('workspace-list-updated', handleWorkspaceMembershipChanged)
      window.addEventListener('workspace-access-updated', handleWorkspaceMembershipChanged)
    }
    activeListeners += 1
    void refreshIncomingInvitationsCount()
  })

  onUnmounted(() => {
    activeListeners = Math.max(0, activeListeners - 1)
    if (activeListeners === 0) {
      window.removeEventListener('workspace-list-updated', handleWorkspaceMembershipChanged)
      window.removeEventListener('workspace-access-updated', handleWorkspaceMembershipChanged)
    }
  })

  return {
    incomingInvitationsCount,
    refreshIncomingInvitationsCount,
  }
}
