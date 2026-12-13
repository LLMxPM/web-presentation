<!-- 文件功能：承载工作空间成员列表、显式两步邀请流程、已发出待处理邀请及权限调整操作。 -->
<template>
  <div class="space-y-5">
    <!-- 邀请新成员（仅活跃空间所有者可见） -->
    <section
      v-if="isOwner && !archivedMode"
      class="rounded-ui-xl border border-border bg-surface p-5 shadow-xs"
    >
      <div class="flex flex-wrap items-start justify-between gap-2">
        <div>
          <h2 class="text-base font-semibold text-text-strong">邀请协作人员</h2>
          <p class="mt-0.5 text-xs text-text-muted">
            成员可读取空间内现有和将来的全部内容（含未挂项目的页面、源码、历史版本和组件草稿）；编辑者可修改、导出并使用个人 AI 配置处理内容。
          </p>
        </div>
      </div>

      <div
        v-if="!workspace.collaboration_enabled"
        class="mt-3 rounded-ui-lg border border-border-muted bg-canvas/60 px-3.5 py-2.5 text-xs text-text-secondary"
      >
        当前部署已关闭新增授权，暂不支持发送新邀请。仍可撤回已有邀请或调整/移除现有成员。
      </div>

      <div v-else class="mt-4 space-y-3">
        <div class="flex flex-wrap items-center gap-2">
          <div class="min-w-52 flex-1">
            <UiInput
              v-model="username"
              placeholder="输入待邀请用户的完整用户名"
              aria-label="完整用户名"
              :disabled="busy || !!target"
              @keydown.enter.prevent="!target && handleLookup()"
            />
          </div>
          <UiButton
            v-if="!target"
            variant="secondary"
            :loading="lookupBusy"
            :disabled="!username.trim() || busy"
            @click="handleLookup"
          >
            <UserCheck class="h-4 w-4" />
            核对账号
          </UiButton>
          <UiButton
            v-else
            variant="ghost"
            :disabled="busy"
            @click="clearLookupTarget"
          >
            重新输入
          </UiButton>
        </div>

        <div
          v-if="target"
          class="flex flex-wrap items-center justify-between gap-3 rounded-ui-lg border border-accent-border bg-surface-selected px-3.5 py-3"
        >
          <div class="min-w-0">
            <p class="text-sm font-semibold text-text-strong">
              {{ target.display_name }}
              <span class="ml-1 font-normal text-text-secondary">@{{ target.username }}</span>
              <span class="ml-1 font-mono text-xs text-text-muted">#{{ target.user_id }}</span>
            </p>
            <p class="mt-0.5 text-xs text-text-secondary">已核对账号身份，请选择授予的协作角色后发送邀请。</p>
          </div>
          <div class="flex flex-wrap items-center gap-2">
            <div class="w-28">
              <UiSelect v-model="role" :options="roleOptions" aria-label="邀请角色" />
            </div>
            <UiButton variant="primary" :loading="busy" @click="handleSendInvite">
              <Send class="h-4 w-4" />
              发送邀请
            </UiButton>
          </div>
        </div>
      </div>
    </section>

    <!-- 在册成员列表 -->
    <section class="overflow-hidden rounded-ui-xl border border-border bg-surface shadow-xs">
      <div class="flex flex-wrap items-center justify-between gap-3 border-b border-border-muted px-5 py-3.5">
        <div class="flex items-center gap-2">
          <h2 class="text-base font-semibold text-text-strong">在册成员</h2>
          <UiBadge tone="neutral">{{ membersTotal }} 人</UiBadge>
        </div>
        <UiIconButton label="刷新成员列表" size="sm" :disabled="membersLoading" @click="loadMembers">
          <RefreshCw class="h-4 w-4" />
        </UiIconButton>
      </div>

      <div v-if="membersError" role="alert" class="flex items-center justify-between gap-3 px-5 py-4 text-sm text-danger-strong">
        <span>{{ membersError }}</span>
        <UiButton size="sm" variant="ghost" @click="loadMembers">重试</UiButton>
      </div>

      <div v-else-if="membersLoading" class="px-5 py-10 text-center text-sm text-text-muted">
        正在加载成员列表…
      </div>

      <div v-else-if="members.length === 0" class="px-5 py-10 text-center text-sm text-text-muted">
        暂无成员记录
      </div>

      <div v-else class="overflow-x-auto">
        <table class="w-full min-w-[640px] table-fixed text-left text-sm">
          <thead class="bg-canvas text-xs font-semibold text-text-muted">
            <tr>
              <th class="px-5 py-2.5">成员</th>
              <th class="w-28 px-4 py-2.5">角色</th>
              <th v-if="isOwner" class="w-28 px-4 py-2.5">账号状态</th>
              <th class="w-40 px-4 py-2.5">加入时间</th>
              <th v-if="isOwner" class="w-44 px-5 py-2.5 text-right">操作</th>
            </tr>
          </thead>
          <tbody class="divide-y divide-border-muted">
            <tr v-for="member in members" :key="member.user_id" class="transition-colors hover:bg-surface-hover/40">
              <td class="px-5 py-3">
                <div class="min-w-0">
                  <div class="truncate font-semibold text-text-strong">{{ member.display_name }}</div>
                  <div class="truncate text-xs text-text-muted">@{{ member.username }} · #{{ member.user_id }}</div>
                </div>
              </td>
              <td class="px-4 py-3">
                <UiBadge :tone="member.role === 'owner' ? 'accent' : member.role === 'member' ? 'info' : 'neutral'">
                  {{ roleLabels[member.role] || member.role }}
                </UiBadge>
              </td>
              <td v-if="isOwner" class="px-4 py-3">
                <UiBadge :tone="member.enabled === false ? 'warning' : 'success'">
                  {{ member.enabled === false ? '已停用' : '正常' }}
                </UiBadge>
              </td>
              <td class="px-4 py-3 text-xs text-text-muted">
                {{ member.joined_at ? formatDateTime(member.joined_at) : '-' }}
              </td>
              <td v-if="isOwner" class="px-5 py-3 text-right">
                <div v-if="member.role !== 'owner'" class="inline-flex items-center justify-end gap-1.5">
                  <UiButton
                    v-if="!archivedMode && (member.role === 'member' || (workspace.collaboration_enabled && member.enabled !== false))"
                    variant="ghost"
                    size="sm"
                    :disabled="busy"
                    @click="handleModifyMember(member, 'role')"
                  >
                    {{ member.role === 'member' ? '改为只读' : '设为编辑者' }}
                  </UiButton>
                  <UiDropdownMenu
                    :items="buildMemberActionEntries(member)"
                    @select="handleMemberMenuSelect(member, $event)"
                  >
                    <template #trigger>
                      <UiIconButton size="sm" variant="ghost" label="更多成员操作" :disabled="busy">
                        <MoreHorizontal class="h-4 w-4" />
                      </UiIconButton>
                    </template>
                  </UiDropdownMenu>
                </div>
                <span v-else class="text-xs text-text-disabled">-</span>
              </td>
            </tr>
          </tbody>
        </table>
      </div>

      <PaginationControl
        v-if="membersTotal > pageSize"
        compact
        :page="membersPage"
        :page-size="pageSize"
        :total="membersTotal"
        @update:page="handleMembersPageChange"
      />
    </section>

    <!-- 已发出的待处理邀请（仅活跃空间所有者可见） -->
    <section
      v-if="isOwner && !archivedMode"
      class="overflow-hidden rounded-ui-xl border border-border bg-surface shadow-xs"
    >
      <div class="flex flex-wrap items-center justify-between gap-3 border-b border-border-muted px-5 py-3.5">
        <div class="flex items-center gap-2">
          <h2 class="text-base font-semibold text-text-strong">待处理邀请</h2>
          <UiBadge tone="neutral">{{ outgoingTotal }} 条</UiBadge>
        </div>
        <UiIconButton label="刷新待处理邀请" size="sm" :disabled="outgoingLoading" @click="loadOutgoing">
          <RefreshCw class="h-4 w-4" />
        </UiIconButton>
      </div>

      <div v-if="outgoingError" role="alert" class="flex items-center justify-between gap-3 px-5 py-4 text-sm text-danger-strong">
        <span>{{ outgoingError }}</span>
        <UiButton size="sm" variant="ghost" @click="loadOutgoing">重试</UiButton>
      </div>

      <div v-else-if="outgoingLoading" class="px-5 py-8 text-center text-sm text-text-muted">
        正在加载待处理邀请…
      </div>

      <div v-else-if="outgoingInvitations.length === 0" class="px-5 py-8 text-center text-sm text-text-muted">
        当前没有待对方确认的邀请
      </div>

      <div v-else class="divide-y divide-border-muted">
        <div
          v-for="inviteItem in outgoingInvitations"
          :key="inviteItem.id"
          class="flex flex-wrap items-center justify-between gap-3 px-5 py-3.5"
        >
          <div class="min-w-0 flex-1">
            <div class="flex flex-wrap items-center gap-2">
              <span class="font-semibold text-text-strong">{{ inviteItem.recipient.display_name }}</span>
              <span class="text-xs text-text-muted">@{{ inviteItem.recipient.username }}</span>
              <UiBadge tone="info">{{ roleLabels[inviteItem.role] || inviteItem.role }}</UiBadge>
            </div>
            <p class="mt-1 text-xs text-text-muted">
              邀请有效期至 {{ formatDateTime(inviteItem.expires_at) }}
            </p>
          </div>
          <UiButton
            size="sm"
            variant="ghost"
            :disabled="busy"
            @click="handleWithdrawInvite(inviteItem)"
          >
            撤回邀请
          </UiButton>
        </div>
      </div>

      <PaginationControl
        v-if="outgoingTotal > pageSize"
        compact
        :page="outgoingPage"
        :page-size="pageSize"
        :total="outgoingTotal"
        @update:page="handleOutgoingPageChange"
      />
    </section>
  </div>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { ArrowRightLeft, MoreHorizontal, RefreshCw, Send, Trash2, UserCheck } from '@lucide/vue'

import { getErrorMessage } from '@/api/http'
import { membership, pageSize, roleLabels, type AssignableRole } from '@/api/membership'
import {
  UiBadge,
  UiButton,
  UiDropdownMenu,
  UiIconButton,
  UiInput,
  UiSelect,
  type DropdownMenuEntry,
} from '@/components/ui'
import PaginationControl from '@/components/ui/PaginationControl.vue'
import type { WorkspaceItem } from '@/types/api'
import type { InvitationItem, MemberItem, Person } from '@/types/api.generated'
import { formatDateTime } from '@/utils/format'
import { createConfirm, Message } from '@/utils/message'

const props = withDefaults(defineProps<{
  /** 当前工作空间详情。 */
  workspace: WorkspaceItem
  /** 已归档空间治理模式：仅支持查看成员与移除，不展示邀请或移交。 */
  archivedMode?: boolean
}>(), {
  archivedMode: false,
})

const emit = defineEmits<{
  'ownership-transferred': []
  'member-changed': []
}>()

const isOwner = computed(() => props.workspace.my_role === 'owner')
const roleOptions = [
  { label: '只读', value: 'viewer' },
  { label: '编辑者', value: 'member' },
]

const username = ref('')
const role = ref<AssignableRole>('viewer')
const target = ref<Person>()
const lookupBusy = ref(false)
const busy = ref(false)

const members = ref<MemberItem[]>([])
const membersPage = ref(1)
const membersTotal = ref(0)
const membersLoading = ref(false)
const membersError = ref('')

const outgoingInvitations = ref<InvitationItem[]>([])
const outgoingPage = ref(1)
const outgoingTotal = ref(0)
const outgoingLoading = ref(false)
const outgoingError = ref('')

let membersGeneration = 0
let outgoingGeneration = 0

watch(username, () => {
  target.value = undefined
})

/**
 * 构建成员行“更多操作”下拉菜单项，区分移交所有权与危险移除。
 * @param member 目标成员
 */
function buildMemberActionEntries(member: MemberItem): DropdownMenuEntry[] {
  const entries: DropdownMenuEntry[] = []
  if (
    !props.archivedMode
    && member.role === 'member'
    && member.enabled !== false
    && props.workspace.collaboration_enabled
  ) {
    entries.push({
      label: '移交所有权',
      value: 'transfer',
      icon: ArrowRightLeft,
    })
  }
  if (entries.length > 0) {
    entries.push({ separator: true })
  }
  entries.push({
    label: '移除成员',
    value: 'remove',
    icon: Trash2,
    danger: true,
  })
  return entries
}

/**
 * 响应成员行更多菜单选择。
 * @param member 目标成员
 * @param action 菜单命令值
 */
function handleMemberMenuSelect(member: MemberItem, action: string): void {
  if (action === 'transfer' || action === 'remove') {
    void handleModifyMember(member, action)
  }
}

/**
 * 加载在册成员分页数据。
 */
async function loadMembers(): Promise<void> {
  const current = ++membersGeneration
  membersLoading.value = true
  membersError.value = ''
  try {
    const result = await membership.members(props.workspace.id, membersPage.value)
    if (current !== membersGeneration) return
    membersTotal.value = result.total
    if (!result.items.length && membersPage.value > 1) {
      membersPage.value -= 1
      void loadMembers()
      return
    }
    members.value = result.items
  } catch (cause) {
    if (current === membersGeneration) {
      membersError.value = getErrorMessage(cause, '加载成员列表失败。')
    }
  } finally {
    if (current === membersGeneration) {
      membersLoading.value = false
    }
  }
}

/**
 * 加载待处理发出邀请分页数据。
 */
async function loadOutgoing(): Promise<void> {
  if (!isOwner.value || props.archivedMode) {
    outgoingInvitations.value = []
    outgoingTotal.value = 0
    return
  }
  const current = ++outgoingGeneration
  outgoingLoading.value = true
  outgoingError.value = ''
  try {
    const result = await membership.outgoing(props.workspace.id, outgoingPage.value)
    if (current !== outgoingGeneration) return
    outgoingTotal.value = result.total
    if (!result.items.length && outgoingPage.value > 1) {
      outgoingPage.value -= 1
      void loadOutgoing()
      return
    }
    outgoingInvitations.value = result.items
  } catch (cause) {
    if (current === outgoingGeneration) {
      outgoingError.value = getErrorMessage(cause, '加载待处理邀请失败。')
    }
  } finally {
    if (current === outgoingGeneration) {
      outgoingLoading.value = false
    }
  }
}

/**
 * 核对被邀请用户的账号信息。
 */
async function handleLookup(): Promise<void> {
  const account = username.value.trim()
  if (!account || lookupBusy.value || busy.value) return
  const currentSpaceId = props.workspace.id
  lookupBusy.value = true
  try {
    const person = await membership.lookup(currentSpaceId, account)
    if (username.value.trim() === account && props.workspace.id === currentSpaceId) {
      target.value = person
    }
  } catch (cause) {
    Message.error(getErrorMessage(cause, '核对账号失败。'))
  } finally {
    lookupBusy.value = false
  }
}

/**
 * 清空已核对账号，允许重新输入用户名。
 */
function clearLookupTarget(): void {
  target.value = undefined
  username.value = ''
}

/**
 * 向已核对用户发出站内协作邀请。
 */
async function handleSendInvite(): Promise<void> {
  if (!target.value || busy.value) return
  const person = target.value
  busy.value = true
  try {
    await membership.invite(props.workspace.id, person, role.value)
    Message.success('邀请已发送。')
    target.value = undefined
    username.value = ''
    role.value = 'viewer'
    window.dispatchEvent(new Event('workspace-list-updated'))
    await loadOutgoing()
  } catch (cause) {
    Message.error(getErrorMessage(cause, '发送邀请失败。'))
  } finally {
    busy.value = false
  }
}

/**
 * 撤回尚未处理的站内邀请。
 * @param item 待撤回邀请条目
 */
async function handleWithdrawInvite(item: InvitationItem): Promise<void> {
  if (busy.value) return
  if (!await createConfirm(`确定撤回发给 @${item.recipient.username} 的邀请吗？`, '撤回邀请')) {
    return
  }

  busy.value = true
  try {
    await membership.withdraw(props.workspace.id, item.id)
    Message.success('邀请已撤回。')
    window.dispatchEvent(new Event('workspace-list-updated'))
    await loadOutgoing()
  } catch (cause) {
    Message.error(getErrorMessage(cause, '撤回邀请失败。'))
    await loadOutgoing()
  } finally {
    busy.value = false
  }
}

/**
 * 二次确认后调整成员角色、移除成员或移交工作空间所有权。
 * @param member 目标成员
 * @param action 变更动作类型
 */
async function handleModifyMember(member: MemberItem, action: 'role' | 'remove' | 'transfer'): Promise<void> {
  if (busy.value) return
  const nextRole: AssignableRole = member.role === 'member' ? 'viewer' : 'member'
  const detailText = action === 'transfer'
    ? '移交后你将转为编辑者，未处理的邀请将自动撤回。'
    : action === 'remove'
      ? '移除后该成员将失去全部空间访问权。'
      : `将其设为${roleLabels[nextRole]}。`

  const confirmed = await createConfirm(
    `${props.workspace.name} · @${member.username}（#${member.user_id}）：${detailText}该成员的进行中任务将停止。`,
    action === 'transfer' ? '确认移交所有权' : action === 'remove' ? '确认移除成员' : '确认变更角色',
  )
  if (!confirmed) return

  busy.value = true
  try {
    if (action === 'transfer') {
      await membership.transfer(props.workspace, member)
      Message.success('所有权已移交。')
      window.dispatchEvent(new Event('workspace-list-updated'))
      emit('ownership-transferred')
      return
    }
    if (action === 'remove') {
      await membership.remove(props.workspace.id, member)
      Message.success('成员已移除。')
    } else {
      await membership.change(props.workspace.id, member, nextRole)
      Message.success('成员角色已更新。')
    }
    window.dispatchEvent(new Event('workspace-list-updated'))
    emit('member-changed')
    await loadMembers()
  } catch (cause) {
    Message.error(getErrorMessage(cause, '成员操作失败。'))
    await loadMembers()
  } finally {
    busy.value = false
  }
}

/**
 * 切换成员分页页码。
 * @param nextPage 目标页码
 */
function handleMembersPageChange(nextPage: number): void {
  membersPage.value = nextPage
  void loadMembers()
}

/**
 * 切换发出邀请分页页码。
 * @param nextPage 目标页码
 */
function handleOutgoingPageChange(nextPage: number): void {
  outgoingPage.value = nextPage
  void loadOutgoing()
}

watch(
  () => [props.workspace.id, props.workspace.my_role, props.archivedMode] as const,
  () => {
    membersPage.value = 1
    outgoingPage.value = 1
    username.value = ''
    target.value = undefined
    role.value = 'viewer'
    void loadMembers()
    void loadOutgoing()
  },
  { immediate: true },
)
</script>
