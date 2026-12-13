<!-- 文件功能：头部导航条的工作空间快速切换组件，提供启用空间检索切换、新建空间以及前往全部工作空间管理入口。 -->
<template>
  <div class="workspace-switcher relative shrink-0" data-testid="workspace-switcher">
    <UiPopover
      :open="dropdownVisible"
      side="bottom"
      align="start"
      :side-offset="8"
      content-class="!p-0 w-80 max-w-[92vw] rounded-2xl shadow-xl"
      @update:open="dropdownVisible = $event"
    >
      <template #trigger>
        <UiButton
          variant="ghost"
          content-align="start"
          data-testid="workspace-switcher-trigger"
          class="flex min-w-[10rem] max-w-[20rem] cursor-pointer select-none items-center gap-2 rounded-ui-lg bg-transparent transition-all hover:bg-surface-hover"
          :class="triggerClass"
        >
          <span class="flex h-5 w-5 shrink-0 items-center justify-center text-accent">
            <LayoutGrid class="h-5 w-5" />
          </span>
          <span class="min-w-0 flex-1 truncate text-sm font-bold text-accent-hover">
            {{ currentWorkspace?.name || '请选择空间' }}
          </span>
          <UiBadge
            v-if="currentWorkspace?.my_role"
            :tone="resolveRoleTone(currentWorkspace.my_role)"
            size="sm"
            data-testid="workspace-switcher-role-badge"
            class="shrink-0 rounded-full px-1.5 py-0.5 text-[11px] leading-none"
          >
            <component :is="resolveRoleIcon(currentWorkspace.my_role)" class="h-3 w-3 shrink-0" aria-hidden="true" />
            <span>{{ roleLabels[currentWorkspace.my_role] || '成员' }}</span>
          </UiBadge>
          <UiBadge
            v-if="incomingInvitationsCount > 0"
            tone="warning"
            size="sm"
            data-testid="workspace-switcher-invite-badge"
            class="shrink-0 rounded-full px-1.5 py-0.5 text-[11px] leading-none"
            :title="`有 ${incomingInvitationsCount} 条待处理工作空间邀请`"
          >
            {{ incomingInvitationsCount }}
          </UiBadge>
          <ChevronDown
            class="h-4 w-4 shrink-0 text-text-muted transition-transform duration-200"
            :class="{ 'rotate-180': dropdownVisible }"
          />
        </UiButton>
      </template>

      <div class="py-2">
        <div class="mb-1 flex items-center justify-between gap-3 border-b border-border-muted px-4 py-2">
          <span class="text-[11px] font-bold uppercase tracking-widest text-text-muted">切换工作空间</span>
          <span class="text-[11px] text-text-muted">{{ activeWorkspaces.length }} 个</span>
        </div>

        <div class="flex flex-col gap-2 px-3 py-2">
          <UiInput v-model="search" placeholder="搜索空间名称、编码或所有者" aria-label="搜索空间" />
          <UiSegmentedControl v-model="filter" :options="filterOptions" />
        </div>

        <div class="max-h-60 overflow-y-auto px-1.5 py-1">
          <UiButton
            v-for="ws in activeWorkspaces"
            :key="ws.id"
            variant="ghost"
            content-align="between"
            class="mb-0.5 h-auto w-full rounded-xl px-3 py-2 text-left text-sm font-semibold transition-all"
            :class="ws.id === currentWorkspaceId ? 'bg-surface-selected text-accent-hover' : 'text-text-emphasis hover:bg-surface-hover'"
            @click="handleSwitch(ws.id)"
          >
            <span class="flex min-w-0 flex-1 items-center gap-2">
              <span
                class="h-2 w-2 shrink-0 rounded-full"
                :class="ws.id === currentWorkspaceId ? 'bg-accent-emphasis' : 'bg-border'"
              />
              <span class="min-w-0 flex-1">
                <span class="flex min-w-0 items-center gap-1.5">
                  <span class="min-w-0 truncate">{{ ws.name }}</span>
                  <UiBadge
                    v-if="ws.my_role"
                    :tone="resolveRoleTone(ws.my_role)"
                    size="sm"
                    class="shrink-0 rounded-full px-1.5 py-0.5 text-[10px] leading-none"
                  >
                    {{ roleLabels[ws.my_role] || '成员' }}
                  </UiBadge>
                </span>
                <span class="block truncate text-xs font-normal text-text-muted">
                  {{ ws.code }}{{ ws.owner_summary ? ` · @${ws.owner_summary.username}` : '' }}
                </span>
              </span>
            </span>
            <Check v-if="ws.id === currentWorkspaceId" class="h-4 w-4 shrink-0 text-accent-emphasis" />
          </UiButton>

          <div v-if="activeWorkspaces.length === 0" class="px-4 py-6 text-center text-xs italic text-text-disabled">
            暂无匹配的工作空间
          </div>
        </div>

        <div class="mt-2 space-y-1 border-t border-border-muted px-2 pt-2">
          <UiButton
            v-if="incomingInvitationsCount > 0"
            variant="ghost"
            size="sm"
            content-align="between"
            data-testid="workspace-switcher-invitations"
            class="w-full text-warning-strong hover:bg-warning-muted/40"
            @click="goToAllWorkspaces('invitations')"
          >
            <span class="inline-flex items-center gap-1.5">
              <Mail class="h-4 w-4" />
              收到的邀请
            </span>
            <UiBadge tone="warning" size="sm">{{ incomingInvitationsCount }}</UiBadge>
          </UiButton>

          <UiButton
            variant="ghost"
            size="sm"
            content-align="start"
            class="w-full text-accent hover:bg-surface-selected"
            @click="openCreate"
          >
            <Plus class="h-4 w-4" />
            新建工作空间
          </UiButton>

          <UiButton
            variant="ghost"
            size="sm"
            content-align="start"
            data-testid="workspace-switcher-manage-all"
            class="w-full text-text-secondary hover:bg-surface-hover"
            @click="goToAllWorkspaces('active')"
          >
            <FolderCog class="h-4 w-4" />
            管理全部工作空间
          </UiButton>
        </div>
      </div>
    </UiPopover>

    <WorkspaceCreateDialog v-model:open="dialogVisible" @created="handleCreated" />
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, type Component } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Check, ChevronDown, Crown, Eye, FolderCog, LayoutGrid, Mail, Pencil, Plus } from '@lucide/vue'

import { listWorkspaces, touchWorkspace } from '@/api/catalog'
import { roleLabels } from '@/api/membership'
import { UiBadge, UiButton, UiInput, UiPopover, UiSegmentedControl } from '@/components/ui'
import WorkspaceCreateDialog from '@/components/workspace/WorkspaceCreateDialog.vue'
import { useIncomingInvitationsCount } from '@/composables/useIncomingInvitationsCount'
import type { WorkspaceItem } from '@/types/api'
import { reportClientError } from '@/utils/client-logger'
import { resolveGlobalReturnPath } from '@/utils/global-page-navigation'
import {
  buildAllWorkspacesPath,
  buildWorkspaceHomePath,
  type AllWorkspacesTab,
} from '@/utils/workspace-routes'

const route = useRoute()
const router = useRouter()
const { incomingInvitationsCount } = useIncomingInvitationsCount()

const props = withDefaults(defineProps<{
  prominent?: boolean
}>(), {
  prominent: false,
})

const workspaces = ref<WorkspaceItem[]>([])
const dropdownVisible = ref(false)
const dialogVisible = ref(false)
const filter = ref<'all' | 'owned' | 'joined'>('all')
const search = ref('')

const filterOptions = [
  { label: '全部', value: 'all' },
  { label: '我拥有', value: 'owned' },
  { label: '我加入', value: 'joined' },
]

const currentWorkspaceId = computed(() => {
  const idStr = route.params.workspaceId as string
  return idStr ? parseInt(idStr, 10) : null
})

const activeWorkspaces = computed(() => workspaces.value.filter((item) => {
  if (item.status !== 'active') return false
  if (filter.value !== 'all' && (item.my_role === 'owner') !== (filter.value === 'owned')) return false
  const keyword = search.value.trim().toLowerCase()
  if (!keyword) return true
  return [item.name, item.code, item.owner_summary?.username, item.owner_summary?.display_name]
    .some(text => text?.toLowerCase().includes(keyword))
}))

const currentWorkspace = computed(() => {
  if (!currentWorkspaceId.value) return null
  return workspaces.value.find(w => w.id === currentWorkspaceId.value) || null
})

const triggerClass = computed(() => ({
  'bg-surface-hover': dropdownVisible.value && !props.prominent,
  'ring-2 ring-accent-muted': props.prominent,
  'bg-surface-selected ring-2 ring-accent-ring': props.prominent && dropdownVisible.value,
}))

/**
 * 将工作空间成员角色映射为全站统一的 UiBadge 语义色阶。
 * @param role 工作空间成员角色
 */
function resolveRoleTone(role?: string | null): 'accent' | 'info' | 'neutral' {
  if (role === 'owner') return 'accent'
  if (role === 'member') return 'info'
  return 'neutral'
}

/**
 * 返回与工作空间成员角色对应的身份图标。
 * @param role 工作空间成员角色
 */
function resolveRoleIcon(role?: string | null): Component {
  if (role === 'owner') return Crown
  if (role === 'member') return Pencil
  return Eye
}

/**
 * 加载所有启用的工作空间列表，按最近打开时间排序。
 */
let requestSequence = 0
async function fetchWorkspaces(): Promise<void> {
  const sequence = ++requestSequence
  try {
    const items: WorkspaceItem[] = []
    for (let page = 1; ; page++) {
      const res = await listWorkspaces({
        page,
        page_size: 100,
        status: 'active',
        sort_by: 'last_opened_at',
        sort_order: 'desc',
      })
      if (sequence !== requestSequence) return
      items.push(...res.items)
      if (!res.items.length || items.length >= res.total) break
    }
    workspaces.value = items
  } catch (error) {
    reportClientError(error, { message: 'Failed to load workspaces', component: 'WorkspaceSwitcher' })
  }
}

onMounted(() => {
  void fetchWorkspaces()
  window.addEventListener('workspace-list-updated', fetchWorkspaces)
  window.addEventListener('workspace-access-updated', fetchWorkspaces)
})

onUnmounted(() => {
  window.removeEventListener('workspace-list-updated', fetchWorkspaces)
  window.removeEventListener('workspace-access-updated', fetchWorkspaces)
})

/**
 * 关闭切换下拉菜单。
 */
function closeDropdown(): void {
  dropdownVisible.value = false
}

/**
 * 切换当前选中的工作空间并跳转到其首页。
 * @param id 目标工作空间 ID
 */
function handleSwitch(id: number): void {
  closeDropdown()
  if (id !== currentWorkspaceId.value) {
    void touchWorkspace(id).then(() => fetchWorkspaces()).catch(() => {})
    void router.push({ path: buildWorkspaceHomePath(id) })
  }
}

/**
 * 打开新建工作空间弹窗。
 */
function openCreate(): void {
  closeDropdown()
  dialogVisible.value = true
}

/**
 * 新建工作空间后刷新列表并进入新空间首页。
 * @param workspace 新创建的工作空间
 */
async function handleCreated(workspace: WorkspaceItem): Promise<void> {
  await fetchWorkspaces()
  void router.push({ path: buildWorkspaceHomePath(workspace.id) })
}

/**
 * 前往顶层「全部工作空间」页面，携带当前页面路径以便一键返回。
 * @param tab 目标页签
 */
function goToAllWorkspaces(tab: AllWorkspacesTab): void {
  closeDropdown()
  const returnTo = resolveGlobalReturnPath(route.fullPath)
  void router.push(buildAllWorkspacesPath({ tab, returnTo }))
}
</script>
