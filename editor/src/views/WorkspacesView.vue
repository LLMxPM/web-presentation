<!-- 文件功能：顶层「全部工作空间」管理页面，统一承载启用空间、已归档空间治理与站内邀请收件箱。 -->
<template>
  <section data-testid="workspaces-view" class="mx-auto max-w-[1600px] space-y-4 p-4 pb-12">
    <PageHeader
      :icon="LayoutGrid"
      title="全部工作空间"
      description="集中管理你拥有与加入的工作空间、恢复已归档空间，以及处理收到的协作邀请。"
      description-label="查看管理说明"
    >
      <template #actions>
        <UiButton variant="primary" size="md" @click="createDialogOpen = true">
          <template #icon>
            <Plus class="h-4 w-4" />
          </template>
          新建工作空间
        </UiButton>
      </template>
    </PageHeader>

    <UiTabs
      :model-value="activeTab"
      :items="tabItems"
      @update:model-value="handleTabChange"
    >
      <!-- 启用中工作空间 -->
      <template #active>
        <div class="space-y-4 pt-4">
          <CommandBar label="启用工作空间筛选">
            <SimpleSearchBar
              v-model="activeKeyword"
              class="w-full min-w-56 max-w-sm"
              placeholder="搜索空间名称、编码或所有者"
              aria-label="搜索启用中的工作空间"
            />
            <div class="w-56 shrink-0">
              <UiSegmentedControl
                v-model="activeRelationFilter"
                :options="relationFilterOptions"
              />
            </div>
            <span class="shrink-0 text-xs text-text-secondary">共 {{ filteredActiveWorkspaces.length }} 个空间</span>
            <template #actions>
              <UiIconButton label="刷新启用空间列表" size="md" :disabled="activeLoading" @click="loadActiveWorkspaces">
                <RefreshCw class="h-4 w-4" />
              </UiIconButton>
            </template>
          </CommandBar>

          <DataState
            :state="activeState"
            :title="activeError ? '无法加载工作空间列表' : activeWorkspaces.length === 0 ? '暂无启用的工作空间' : '没有匹配的工作空间'"
            :description="activeError || '可调整筛选条件，或新建一个工作空间开始创作。'"
            @retry="loadActiveWorkspaces"
          >
            <template #empty>
              <UiButton v-if="activeWorkspaces.length === 0" class="mt-2" @click="createDialogOpen = true">
                <template #icon>
                  <Plus class="h-4 w-4" />
                </template>
                新建工作空间
              </UiButton>
            </template>

            <div class="grid grid-cols-[repeat(auto-fill,minmax(min(100%,21rem),1fr))] gap-4">
              <article
                v-for="ws in filteredActiveWorkspaces"
                :key="ws.id"
                class="flex flex-col justify-between rounded-ui-xl border border-border bg-surface p-4 shadow-xs transition-colors hover:border-border-strong"
              >
                <div class="space-y-2.5">
                  <div class="flex items-start justify-between gap-2">
                    <div class="min-w-0 flex-1">
                      <h2 class="truncate text-base font-semibold text-text-strong" :title="ws.name">{{ ws.name }}</h2>
                      <p class="mt-0.5 truncate font-mono text-[11px] text-text-muted">{{ ws.code }}</p>
                    </div>
                    <UiBadge :tone="ws.my_role === 'owner' ? 'accent' : ws.my_role === 'member' ? 'info' : 'neutral'">
                      {{ roleLabels[ws.my_role || ''] || '成员' }}
                    </UiBadge>
                  </div>

                  <p class="line-clamp-2 min-h-9 text-xs leading-4.5 text-text-secondary">
                    {{ ws.description || '此工作空间暂未填写描述。' }}
                  </p>

                  <div class="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-text-muted">
                    <span class="truncate">
                      所有者：{{ ws.owner_summary ? `@${ws.owner_summary.username}` : '-' }}
                    </span>
                    <span>成员 {{ ws.member_count }} 人</span>
                    <span>{{ ws.last_opened_at ? `最近访问 ${formatDateTime(ws.last_opened_at)}` : `更新于 ${formatDateTime(ws.updated_at)}` }}</span>
                  </div>
                </div>

                <div class="mt-4 flex items-center justify-between gap-2 border-t border-border-muted pt-3">
                  <div class="flex items-center gap-2">
                    <UiButton size="sm" variant="primary" @click="enterWorkspace(ws.id)">
                      进入空间
                    </UiButton>
                    <UiButton size="sm" variant="secondary" @click="openWorkspaceSettings(ws.id)">
                      <Settings class="h-3.5 w-3.5" />
                      设置
                    </UiButton>
                  </div>

                  <UiDropdownMenu
                    :items="buildActiveWorkspaceMenuItems(ws)"
                    @select="handleActiveWorkspaceMenu(ws, $event)"
                  >
                    <template #trigger>
                      <UiIconButton size="sm" variant="ghost" :label="`更多操作：${ws.name}`" :disabled="actionBusyId === ws.id">
                        <MoreHorizontal class="h-4 w-4" />
                      </UiIconButton>
                    </template>
                  </UiDropdownMenu>
                </div>
              </article>
            </div>
          </DataState>
        </div>
      </template>

      <!-- 已归档工作空间 -->
      <template #archived>
        <div class="space-y-4 pt-4">
          <CommandBar label="已归档工作空间筛选">
            <SimpleSearchBar
              v-model="archivedKeyword"
              class="w-full min-w-56 max-w-sm"
              placeholder="按名称或编码搜索已归档空间"
              aria-label="搜索已归档工作空间"
            />
            <span class="shrink-0 text-xs text-text-secondary">共 {{ filteredArchivedWorkspaces.length }} 个归档空间</span>
            <template #actions>
              <UiIconButton label="刷新归档空间列表" size="md" :disabled="archivedLoading" @click="loadArchivedWorkspaces">
                <RefreshCw class="h-4 w-4" />
              </UiIconButton>
            </template>
          </CommandBar>

          <DataState
            :state="archivedState"
            :title="archivedError ? '无法加载已归档工作空间' : archivedWorkspaces.length === 0 ? '暂无已归档工作空间' : '没有匹配的归档空间'"
            :description="archivedError || '所有者恢复空间后，它会重新出现在启用中列表与顶部切换器里。'"
            @retry="loadArchivedWorkspaces"
          >
            <div class="divide-y divide-border-muted overflow-hidden rounded-ui-xl border border-border bg-surface shadow-xs">
              <div
                v-for="ws in filteredArchivedWorkspaces"
                :key="ws.id"
                class="flex flex-wrap items-center justify-between gap-4 px-5 py-4"
              >
                <div class="min-w-0 flex-1 space-y-1">
                  <div class="flex flex-wrap items-center gap-2">
                    <h3 class="truncate text-sm font-semibold text-text-strong">{{ ws.name }}</h3>
                    <span class="font-mono text-[11px] text-text-muted">{{ ws.code }}</span>
                    <UiBadge :tone="ws.my_role === 'owner' ? 'accent' : 'neutral'">
                      {{ roleLabels[ws.my_role || ''] || '成员' }}
                    </UiBadge>
                  </div>
                  <p class="line-clamp-2 text-xs text-text-secondary">
                    {{ ws.description || '此工作空间尚未添加描述。' }}
                  </p>
                  <div class="flex flex-wrap items-center gap-4 text-xs text-text-muted">
                    <span>成员 {{ ws.member_count }} 人</span>
                    <span>更新于 {{ formatDateTime(ws.updated_at) }}</span>
                  </div>
                </div>

                <div class="flex shrink-0 items-center gap-2">
                  <template v-if="ws.my_role === 'owner' || !ws.my_role">
                    <UiButton
                      size="sm"
                      variant="ghost"
                      :disabled="actionBusyId === ws.id"
                      @click="openArchivedGovernance(ws)"
                    >
                      <Users class="h-3.5 w-3.5" />
                      成员与记录
                    </UiButton>
                    <UiButton
                      size="sm"
                      variant="secondary"
                      :loading="actionBusyId === ws.id"
                      @click="handleRestoreWorkspace(ws)"
                    >
                      恢复空间
                    </UiButton>
                  </template>
                  <UiButton
                    v-else
                    size="sm"
                    variant="ghost"
                    :loading="actionBusyId === ws.id"
                    @click="handleLeaveWorkspace(ws)"
                  >
                    退出空间
                  </UiButton>
                </div>
              </div>
            </div>
          </DataState>
        </div>
      </template>

      <!-- 收到的邀请 -->
      <template #invitations>
        <div class="space-y-4 pt-4">
          <div class="flex flex-wrap items-center justify-between gap-3 rounded-ui-lg border border-border bg-surface px-4 py-3 text-xs text-text-secondary">
            <span>接受邀请后，你授权访问“所有空间”的个人访问令牌也会按当前角色和令牌范围访问新加入的空间。</span>
            <UiIconButton label="刷新收到的邀请" size="sm" :disabled="invitationsLoading" @click="loadInvitations">
              <RefreshCw class="h-4 w-4" />
            </UiIconButton>
          </div>

          <DataState
            :state="invitationsState"
            :title="invitationsError ? '无法加载收到的邀请' : '当前没有待处理的邀请'"
            :description="invitationsError || '当其他空间所有者向你发送协作邀请时，会显示在这里。'"
            @retry="loadInvitations"
          >
            <div class="divide-y divide-border-muted overflow-hidden rounded-ui-xl border border-border bg-surface shadow-xs">
              <div
                v-for="inviteItem in invitations"
                :key="inviteItem.id"
                class="flex flex-wrap items-center justify-between gap-4 px-5 py-4"
              >
                <div class="min-w-0 flex-1 space-y-1">
                  <div class="flex flex-wrap items-center gap-2">
                    <h3 class="truncate text-sm font-semibold text-text-strong">{{ inviteItem.workspace_name }}</h3>
                    <span class="font-mono text-[11px] text-text-muted">{{ inviteItem.workspace_code }}</span>
                    <UiBadge tone="info">{{ roleLabels[inviteItem.role] || inviteItem.role }}</UiBadge>
                  </div>
                  <p class="text-xs text-text-secondary">
                    来自 {{ inviteItem.sender.display_name }}（@{{ inviteItem.sender.username }}）的邀请 · 有效期至 {{ formatDateTime(inviteItem.expires_at) }}
                  </p>
                </div>

                <div class="flex shrink-0 items-center gap-2">
                  <UiButton
                    size="sm"
                    variant="ghost"
                    :disabled="invitationBusyId === inviteItem.id"
                    @click="handleDeclineInvitation(inviteItem)"
                  >
                    拒绝
                  </UiButton>
                  <UiButton
                    size="sm"
                    variant="primary"
                    :loading="invitationBusyId === inviteItem.id"
                    @click="handleAcceptInvitation(inviteItem)"
                  >
                    接受并进入
                  </UiButton>
                </div>
              </div>

              <PaginationControl
                v-if="invitationsTotal > pageSize"
                compact
                :page="invitationsPage"
                :page-size="pageSize"
                :total="invitationsTotal"
                @update:page="handleInvitationsPageChange"
              />
            </div>
          </DataState>
        </div>
      </template>
    </UiTabs>

    <WorkspaceCreateDialog
      v-model:open="createDialogOpen"
      @created="handleWorkspaceCreated"
    />

    <ArchivedWorkspaceGovernanceDialog
      v-model:open="governanceDialogOpen"
      :workspace="governanceTarget"
      @member-changed="loadArchivedWorkspaces"
    />
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Archive, LayoutGrid, LogOut, MoreHorizontal, Plus, RefreshCw, Settings, Users } from '@lucide/vue'

import { listWorkspaces, touchWorkspace, updateWorkspace } from '@/api/catalog'
import { getErrorMessage } from '@/api/http'
import { membership, pageSize, roleLabels } from '@/api/membership'
import CommandBar from '@/components/patterns/CommandBar.vue'
import DataState from '@/components/patterns/DataState.vue'
import PageHeader from '@/components/patterns/PageHeader.vue'
import SimpleSearchBar from '@/components/patterns/SimpleSearchBar.vue'
import {
  UiBadge,
  UiButton,
  UiDropdownMenu,
  UiIconButton,
  UiSegmentedControl,
  UiTabs,
  type DropdownMenuEntry,
} from '@/components/ui'
import PaginationControl from '@/components/ui/PaginationControl.vue'
import ArchivedWorkspaceGovernanceDialog from '@/components/workspace/ArchivedWorkspaceGovernanceDialog.vue'
import WorkspaceCreateDialog from '@/components/workspace/WorkspaceCreateDialog.vue'
import { useIncomingInvitationsCount } from '@/composables/useIncomingInvitationsCount'
import type { WorkspaceItem } from '@/types/api'
import type { InvitationItem } from '@/types/api.generated'
import { formatDateTime } from '@/utils/format'
import { createConfirm, Message } from '@/utils/message'
import {
  buildWorkspaceHomePath,
  buildWorkspaceSettingsPath,
  type AllWorkspacesTab,
} from '@/utils/workspace-routes'

const route = useRoute()
const router = useRouter()
const { incomingInvitationsCount, refreshIncomingInvitationsCount } = useIncomingInvitationsCount()

const createDialogOpen = ref(false)
const governanceDialogOpen = ref(false)
const governanceTarget = ref<WorkspaceItem | null>(null)
const actionBusyId = ref<number | null>(null)
const invitationBusyId = ref<string | null>(null)

const activeKeyword = ref('')
const activeRelationFilter = ref<'all' | 'owned' | 'joined'>('all')
const relationFilterOptions = [
  { label: '全部', value: 'all' },
  { label: '我拥有', value: 'owned' },
  { label: '我加入', value: 'joined' },
]
const activeWorkspaces = ref<WorkspaceItem[]>([])
const activeLoading = ref(false)
const activeError = ref('')

const archivedKeyword = ref('')
const archivedWorkspaces = ref<WorkspaceItem[]>([])
const archivedLoading = ref(false)
const archivedError = ref('')

const invitations = ref<InvitationItem[]>([])
const invitationsPage = ref(1)
const invitationsTotal = ref(0)
const invitationsLoading = ref(false)
const invitationsError = ref('')

const activeTab = computed<AllWorkspacesTab>(() => {
  const raw = typeof route.query.tab === 'string' ? route.query.tab : ''
  if (raw === 'archived' || raw === 'invitations') return raw
  return 'active'
})

const tabItems = computed(() => {
  const count = invitationsTotal.value || incomingInvitationsCount.value
  return [
    { label: '启用中', value: 'active' },
    { label: '已归档', value: 'archived' },
    { label: count > 0 ? `收到的邀请 (${count})` : '收到的邀请', value: 'invitations' },
  ]
})

const filteredActiveWorkspaces = computed(() => {
  const query = activeKeyword.value.trim().toLowerCase()
  return activeWorkspaces.value.filter((ws) => {
    if (activeRelationFilter.value === 'owned' && ws.my_role !== 'owner') return false
    if (activeRelationFilter.value === 'joined' && ws.my_role === 'owner') return false
    if (!query) return true
    return [ws.name, ws.code, ws.owner_summary?.username, ws.owner_summary?.display_name]
      .some(text => text?.toLowerCase().includes(query))
  })
})

const filteredArchivedWorkspaces = computed(() => {
  const query = archivedKeyword.value.trim().toLowerCase()
  if (!query) return archivedWorkspaces.value
  return archivedWorkspaces.value.filter(ws =>
    [ws.name, ws.code, ws.owner_summary?.username, ws.owner_summary?.display_name]
      .some(text => text?.toLowerCase().includes(query)),
  )
})

const activeState = computed<'loading' | 'empty' | 'error' | 'ready'>(() => {
  if (activeLoading.value && activeWorkspaces.value.length === 0) return 'loading'
  if (activeError.value && activeWorkspaces.value.length === 0) return 'error'
  return filteredActiveWorkspaces.value.length === 0 ? 'empty' : 'ready'
})

const archivedState = computed<'loading' | 'empty' | 'error' | 'ready'>(() => {
  if (archivedLoading.value && archivedWorkspaces.value.length === 0) return 'loading'
  if (archivedError.value && archivedWorkspaces.value.length === 0) return 'error'
  return filteredArchivedWorkspaces.value.length === 0 ? 'empty' : 'ready'
})

const invitationsState = computed<'loading' | 'empty' | 'error' | 'ready'>(() => {
  if (invitationsLoading.value && invitations.value.length === 0) return 'loading'
  if (invitationsError.value && invitations.value.length === 0) return 'error'
  return invitations.value.length === 0 ? 'empty' : 'ready'
})

/**
 * 分页拉取指定状态的全部工作空间列表。
 * @param status 目标状态（active 或 archived）
 */
async function fetchAllWorkspacesByStatus(status: 'active' | 'archived'): Promise<WorkspaceItem[]> {
  const items: WorkspaceItem[] = []
  const sortBy = status === 'active' ? 'last_opened_at' : 'updated_at'
  for (let page = 1; ; page++) {
    const res = await listWorkspaces({
      page,
      page_size: 100,
      status,
      sort_by: sortBy,
      sort_order: 'desc',
    })
    items.push(...res.items)
    if (!res.items.length || items.length >= res.total) break
  }
  return items
}

/**
 * 加载启用中的工作空间列表。
 */
async function loadActiveWorkspaces(): Promise<void> {
  activeLoading.value = true
  activeError.value = ''
  try {
    activeWorkspaces.value = await fetchAllWorkspacesByStatus('active')
  } catch (error) {
    activeError.value = getErrorMessage(error, '加载启用工作空间失败。')
  } finally {
    activeLoading.value = false
  }
}

/**
 * 加载已归档的工作空间列表。
 */
async function loadArchivedWorkspaces(): Promise<void> {
  archivedLoading.value = true
  archivedError.value = ''
  try {
    archivedWorkspaces.value = await fetchAllWorkspacesByStatus('archived')
  } catch (error) {
    archivedError.value = getErrorMessage(error, '加载归档工作空间失败。')
  } finally {
    archivedLoading.value = false
  }
}

/**
 * 加载当前用户收到的待处理邀请列表。
 */
async function loadInvitations(): Promise<void> {
  invitationsLoading.value = true
  invitationsError.value = ''
  try {
    const res = await membership.incoming(invitationsPage.value)
    invitationsTotal.value = res.total
    if (!res.items.length && invitationsPage.value > 1) {
      invitationsPage.value -= 1
      void loadInvitations()
      return
    }
    invitations.value = res.items
    void refreshIncomingInvitationsCount()
  } catch (error) {
    invitationsError.value = getErrorMessage(error, '加载邀请列表失败。')
  } finally {
    invitationsLoading.value = false
  }
}

/**
 * 切换全局空间管理页签并保留已有 returnTo 参数。
 * @param nextTab 目标页签
 */
function handleTabChange(nextTab: string): void {
  const tab: AllWorkspacesTab = nextTab === 'archived' || nextTab === 'invitations' ? nextTab : 'active'
  const nextQuery: Record<string, string> = {}
  if (typeof route.query.returnTo === 'string' && route.query.returnTo) {
    nextQuery.returnTo = route.query.returnTo
  }
  if (tab !== 'active') {
    nextQuery.tab = tab
  }
  void router.replace({ query: nextQuery })
}

/**
 * 构建启用空间卡片“更多操作”菜单。
 * @param workspace 目标空间
 */
function buildActiveWorkspaceMenuItems(workspace: WorkspaceItem): DropdownMenuEntry[] {
  if (workspace.my_role === 'owner') {
    return [{ label: '归档空间', value: 'archive', icon: Archive, danger: true }]
  }
  return [{ label: '退出空间', value: 'leave', icon: LogOut, danger: true }]
}

/**
 * 处理启用空间卡片的更多菜单命令。
 * @param workspace 目标空间
 * @param action 菜单命令值
 */
function handleActiveWorkspaceMenu(workspace: WorkspaceItem, action: string): void {
  if (action === 'archive') {
    void handleArchiveWorkspace(workspace)
  } else if (action === 'leave') {
    void handleLeaveWorkspace(workspace)
  }
}

/**
 * 记录最近访问时间并进入工作空间首页。
 * @param workspaceId 目标工作空间 ID
 */
function enterWorkspace(workspaceId: number): void {
  void touchWorkspace(workspaceId).catch(() => {})
  void router.push(buildWorkspaceHomePath(workspaceId))
}

/**
 * 直接跳转至指定工作空间的设置页。
 * @param workspaceId 目标工作空间 ID
 */
function openWorkspaceSettings(workspaceId: number): void {
  void router.push(buildWorkspaceSettingsPath(workspaceId))
}

/**
 * 新建工作空间后直接进入其首页。
 * @param workspace 新建的工作空间
 */
function handleWorkspaceCreated(workspace: WorkspaceItem): void {
  void router.push(buildWorkspaceHomePath(workspace.id))
}

/**
 * 二次确认后归档指定工作空间并刷新两个状态列表。
 * @param workspace 目标工作空间
 */
async function handleArchiveWorkspace(workspace: WorkspaceItem): Promise<void> {
  if (actionBusyId.value) return
  const confirmed = await createConfirm(
    `归档会暂停所有成员的访问，撤回邀请并停止在途任务。确定归档「${workspace.name}」吗？`,
    '归档工作空间',
  )
  if (!confirmed) return

  actionBusyId.value = workspace.id
  try {
    await updateWorkspace(workspace.id, { status: 'archived' })
    window.dispatchEvent(new CustomEvent('workspace-list-updated'))
    Message.success('工作空间已归档。')
    await Promise.all([loadActiveWorkspaces(), loadArchivedWorkspaces()])
  } catch (error) {
    Message.error(getErrorMessage(error, '归档工作空间失败。'))
  } finally {
    actionBusyId.value = null
  }
}

/**
 * 将已归档工作空间恢复为启用状态。
 * @param workspace 目标归档空间
 */
async function handleRestoreWorkspace(workspace: WorkspaceItem): Promise<void> {
  if (actionBusyId.value) return
  actionBusyId.value = workspace.id
  try {
    await updateWorkspace(workspace.id, { status: 'active' })
    window.dispatchEvent(new CustomEvent('workspace-list-updated'))
    Message.success('工作空间已恢复。')
    await Promise.all([loadArchivedWorkspaces(), loadActiveWorkspaces()])
  } catch (error) {
    Message.error(getErrorMessage(error, '恢复工作空间失败。'))
  } finally {
    actionBusyId.value = null
  }
}

/**
 * 非所有者退出指定工作空间。
 * @param workspace 目标工作空间
 */
async function handleLeaveWorkspace(workspace: WorkspaceItem): Promise<void> {
  if (actionBusyId.value) return
  const confirmed = await createConfirm(
    '退出后将停止你的进行中任务，重新进入需要新的邀请。',
    `退出「${workspace.name}」`,
  )
  if (!confirmed) return

  actionBusyId.value = workspace.id
  try {
    await membership.leave(workspace)
    window.dispatchEvent(new CustomEvent('workspace-list-updated'))
    Message.success('已退出工作空间。')
    await Promise.all([loadActiveWorkspaces(), loadArchivedWorkspaces()])
  } catch (error) {
    Message.error(getErrorMessage(error, '退出工作空间失败。'))
  } finally {
    actionBusyId.value = null
  }
}

/**
 * 打开已归档空间的成员与变更记录治理弹窗。
 * @param workspace 目标归档空间
 */
function openArchivedGovernance(workspace: WorkspaceItem): void {
  governanceTarget.value = workspace
  governanceDialogOpen.value = true
}

/**
 * 接受收到的邀请并立即进入目标工作空间。
 * @param item 邀请记录
 */
async function handleAcceptInvitation(item: InvitationItem): Promise<void> {
  if (invitationBusyId.value) return
  invitationBusyId.value = item.id
  try {
    await membership.accept(item.id)
    window.dispatchEvent(new CustomEvent('workspace-list-updated'))
    Message.success(`已加入「${item.workspace_name}」。`)
    await router.push(buildWorkspaceHomePath(item.workspace_id))
  } catch (error) {
    Message.error(getErrorMessage(error, '接受邀请失败。'))
    await loadInvitations()
  } finally {
    invitationBusyId.value = null
  }
}

/**
 * 拒绝收到的邀请并刷新收件箱。
 * @param item 邀请记录
 */
async function handleDeclineInvitation(item: InvitationItem): Promise<void> {
  if (invitationBusyId.value) return
  const confirmed = await createConfirm(`确定拒绝加入「${item.workspace_name}」的邀请吗？`, '拒绝邀请')
  if (!confirmed) return

  invitationBusyId.value = item.id
  try {
    await membership.decline(item.id)
    window.dispatchEvent(new CustomEvent('workspace-list-updated'))
    Message.success('已拒绝邀请。')
    await loadInvitations()
  } catch (error) {
    Message.error(getErrorMessage(error, '处理邀请失败。'))
    await loadInvitations()
  } finally {
    invitationBusyId.value = null
  }
}

/**
 * 切换邀请列表分页页码。
 * @param nextPage 目标页码
 */
function handleInvitationsPageChange(nextPage: number): void {
  invitationsPage.value = nextPage
  void loadInvitations()
}

/**
 * 响应当前页签切换按需刷新对应数据集。
 */
watch(
  activeTab,
  (tab) => {
    if (tab === 'active') void loadActiveWorkspaces()
    else if (tab === 'archived') void loadArchivedWorkspaces()
    else void loadInvitations()
  },
  { immediate: true },
)

/**
 * 外部空间列表事件变更后刷新当前页签数据。
 */
function handleExternalWorkspaceUpdated(): void {
  if (activeTab.value === 'active') void loadActiveWorkspaces()
  else if (activeTab.value === 'archived') void loadArchivedWorkspaces()
  else void loadInvitations()
}

onMounted(() => {
  window.addEventListener('workspace-list-updated', handleExternalWorkspaceUpdated)
})

onUnmounted(() => {
  window.removeEventListener('workspace-list-updated', handleExternalWorkspaceUpdated)
})
</script>
