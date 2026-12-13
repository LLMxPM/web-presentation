<!-- 文件功能：展示工作空间成员权限与邀请审计变更记录，仅所有者可查看。 -->
<template>
  <section class="overflow-hidden rounded-ui-xl border border-border bg-surface shadow-xs">
    <div class="flex flex-wrap items-center justify-between gap-3 border-b border-border-muted px-5 py-3.5">
      <div class="flex items-center gap-2">
        <h2 class="text-base font-semibold text-text-strong">变更记录</h2>
        <UiBadge tone="neutral">{{ total }} 条</UiBadge>
      </div>
      <UiIconButton label="刷新变更记录" size="sm" :disabled="loading" @click="loadEvents">
        <RefreshCw class="h-4 w-4" />
      </UiIconButton>
    </div>

    <div v-if="error" role="alert" class="flex items-center justify-between gap-3 px-5 py-4 text-sm text-danger-strong">
      <span>{{ error }}</span>
      <UiButton size="sm" variant="ghost" @click="loadEvents">重试</UiButton>
    </div>

    <div v-else-if="loading" class="px-5 py-10 text-center text-sm text-text-muted">
      正在加载变更记录…
    </div>

    <div v-else-if="events.length === 0" class="px-5 py-10 text-center text-sm text-text-muted">
      暂无成员或权限变更记录
    </div>

    <div v-else class="overflow-x-auto">
      <table class="w-full min-w-[640px] table-fixed text-left text-sm">
        <thead class="bg-canvas text-xs font-semibold text-text-muted">
          <tr>
            <th class="w-44 px-5 py-2.5">时间</th>
            <th class="w-36 px-4 py-2.5">动作</th>
            <th class="w-28 px-4 py-2.5">操作者</th>
            <th class="w-28 px-4 py-2.5">目标用户</th>
            <th class="w-36 px-4 py-2.5">角色变更</th>
            <th class="px-5 py-2.5">说明</th>
          </tr>
        </thead>
        <tbody class="divide-y divide-border-muted">
          <tr v-for="event in events" :key="event.id" class="transition-colors hover:bg-surface-hover/40">
            <td class="px-5 py-3 text-xs text-text-muted">{{ formatDateTime(event.created_at) }}</td>
            <td class="px-4 py-3">
              <UiBadge :tone="resolveActionTone(event.action)">
                {{ actionLabels[event.action] || event.action }}
              </UiBadge>
            </td>
            <td class="px-4 py-3 font-mono text-xs text-text-secondary">#{{ event.actor_id }}</td>
            <td class="px-4 py-3 font-mono text-xs text-text-secondary">
              {{ event.target_id ? `#${event.target_id}` : '-' }}
            </td>
            <td class="px-4 py-3 text-xs text-text-emphasis">
              {{ formatRoleTransition(event.before_role, event.after_role) }}
            </td>
            <td class="truncate px-5 py-3 text-xs text-text-muted" :title="event.reason || ''">
              {{ event.reason || '-' }}
            </td>
          </tr>
        </tbody>
      </table>
    </div>

    <PaginationControl
      v-if="total > pageSize"
      compact
      :page="page"
      :page-size="pageSize"
      :total="total"
      @update:page="handlePageChange"
    />
  </section>
</template>

<script setup lang="ts">
import { ref, watch } from 'vue'
import { RefreshCw } from '@lucide/vue'

import { getErrorMessage } from '@/api/http'
import { membership, pageSize, roleLabels } from '@/api/membership'
import { UiBadge, UiButton, UiIconButton } from '@/components/ui'
import PaginationControl from '@/components/ui/PaginationControl.vue'
import type { EventItem } from '@/types/api.generated'
import { formatDateTime } from '@/utils/format'

const props = defineProps<{
  /** 当前工作空间 ID。 */
  workspaceId: number
}>()

const actionLabels: Record<string, string> = {
  invite: '发送邀请',
  accepted: '接受邀请',
  declined: '拒绝邀请',
  revoked: '撤回邀请',
  leave: '主动退出',
  remove: '移除成员',
  role: '变更角色',
  transfer: '移交所有权',
  recover: '应急交接',
  owner_removed: '移除旧所有者',
  owner_demoted: '原所有者降为编辑者',
}

const events = ref<EventItem[]>([])
const page = ref(1)
const total = ref(0)
const loading = ref(false)
const error = ref('')
let generation = 0

/**
 * 按审计动作语义返回徽章色调。
 * @param action 动作代码
 */
function resolveActionTone(action: string): 'neutral' | 'accent' | 'success' | 'warning' | 'danger' | 'info' {
  if (action === 'accepted') return 'success'
  if (action === 'remove' || action === 'owner_removed') return 'danger'
  if (action === 'transfer' || action === 'recover') return 'warning'
  if (action === 'invite' || action === 'role') return 'info'
  return 'neutral'
}

/**
 * 格式化角色变更前后状态文本。
 * @param before 变更前角色
 * @param after 变更后角色
 */
function formatRoleTransition(before: string | null, after: string | null): string {
  const beforeText = before ? (roleLabels[before] || before) : ''
  const afterText = after ? (roleLabels[after] || after) : ''
  if (beforeText && afterText) return `${beforeText} → ${afterText}`
  if (afterText) return afterText
  if (beforeText) return `${beforeText} → 已移除`
  return '-'
}

/**
 * 加载工作空间审计变更记录。
 */
async function loadEvents(): Promise<void> {
  const current = ++generation
  loading.value = true
  error.value = ''
  try {
    const result = await membership.events(props.workspaceId, page.value)
    if (current !== generation) return
    total.value = result.total
    events.value = result.items
  } catch (cause) {
    if (current === generation) {
      error.value = getErrorMessage(cause, '加载变更记录失败。')
    }
  } finally {
    if (current === generation) {
      loading.value = false
    }
  }
}

/**
 * 切换审计记录分页页码。
 * @param nextPage 目标页码
 */
function handlePageChange(nextPage: number): void {
  page.value = nextPage
  void loadEvents()
}

watch(
  () => props.workspaceId,
  () => {
    page.value = 1
    void loadEvents()
  },
  { immediate: true },
)
</script>
