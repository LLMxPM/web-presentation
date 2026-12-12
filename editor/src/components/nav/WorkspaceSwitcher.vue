<!-- 文件功能：头部导航条的工作空间下拉选择组件，支持切换启用空间、归档/恢复工作空间以及新建空间。 -->
<template>
  <div class="workspace-switcher relative shrink-0">
    <UiPopover :open="dropdownVisible" side="bottom" align="start" :side-offset="8" content-class="!p-0 w-80 max-w-[92vw] rounded-2xl shadow-xl" @update:open="dropdownVisible = $event">
      <template #trigger>
        <!-- Trigger -->
        <UiButton variant="ghost" content-align="start"
          class="flex min-w-[10rem] max-w-[17rem] cursor-pointer select-none items-center gap-1.5 rounded-ui-lg bg-transparent  transition-all hover:bg-surface-hover"
          :class="triggerClass"
        >
          <span class="flex h-5 w-5 shrink-0 items-center justify-center text-accent">
            <LayoutGrid class="h-5 w-5" />
          </span>
          <span class="min-w-0 flex-1 truncate text-medium font-extrabold text-accent-hover">{{ currentWorkspace?.name || '请选择空间' }}</span>
          <span class="text-xs text-text-muted">{{ roleLabels[currentWorkspace?.my_role || ''] }}</span>
          <ChevronDown class="h-4 w-4 shrink-0 text-text-muted transition-transform duration-200"
            :class="{ 'rotate-180': dropdownVisible }" />
        </UiButton>
      </template>

      <!-- Dropdown Content -->
      <div class="py-2">
        <div class="px-4 py-2 border-b border-canvas mb-1 flex items-center justify-between gap-3">
          <span class="text-[11px] font-bold text-text-disabled uppercase tracking-widest">所属工作空间</span>
          <UiButton variant="ghost" size="xs" class="text-text-disabled hover:text-text-secondary"
            @click.stop="openArchivedDialog">
            查看已归档
          </UiButton>
        </div>

        <div class="flex flex-col gap-2 px-3 py-2">
          <UiInput v-model="search" placeholder="搜索空间名称、编码或所有者" aria-label="搜索空间" />
          <div class="flex gap-1">
            <UiButton v-for="(label, key) in filters" :key="key" size="sm"
              :variant="filter === key ? 'primary' : 'ghost'" @click="filter = key">{{ label }}</UiButton>
          </div>
        </div>
        <div class="max-h-60 overflow-y-auto px-1.5 py-1">
          <div v-for="ws in activeWorkspaces" :key="ws.id"
            class="w-full flex items-center justify-between px-3 py-2.5 rounded-xl text-sm font-semibold transition-all mb-0.5 group cursor-pointer"
            :class="ws.id === currentWorkspaceId ? 'bg-surface-selected text-accent-hover' : 'text-text-emphasis hover:bg-surface-hover'">
            <UiButton variant="ghost" content-align="start" class="flex h-auto min-w-0 flex-1 items-center gap-2 py-1 text-left" @click="handleSwitch(ws.id)">
              <span class="w-2 h-2 rounded-full shrink-0"
                :class="ws.id === currentWorkspaceId ? 'bg-accent-emphasis' : 'bg-border'"></span>
              <span class="min-w-0">
                <span class="block truncate">{{ ws.name }} · {{ roleLabels[ws.my_role || ''] }}</span>
                <span class="block truncate text-xs font-normal text-text-muted">{{ ws.code }} · @{{ ws.owner_summary?.username }}</span>
              </span>
            </UiButton>
            <div class="flex items-center gap-1.5 shrink-0">
              <UiIconButton v-if="ws.my_role === 'owner'"
                size="xs"
                label="归档工作空间"
                class="bg-surface/0 opacity-0 shadow-none hover:border-border-muted hover:bg-surface hover:text-warning hover:shadow-sm group-hover:opacity-100"
                :disabled="archivingWorkspaceId === ws.id" title="归档工作空间" @click.stop="handleArchiveWorkspace(ws)">
                <Archive class="w-3.5 h-3.5" />
              </UiIconButton>
              <Check v-if="ws.id === currentWorkspaceId" class="w-4 h-4 text-accent-emphasis" />
            </div>
          </div>

          <div v-if="activeWorkspaces.length === 0" class="px-4 py-6 text-center text-text-disabled text-xs italic">
            暂无可用空间
          </div>
        </div>

        <div class="mt-2 pt-1.5 border-t border-border-muted px-1.5">
          <div class="flex flex-wrap gap-1">
            <UiButton v-if="currentWorkspace" size="sm" variant="ghost" @click="openTeam(false)">空间成员 · {{ currentWorkspace.member_count }}</UiButton>
            <UiButton size="sm" variant="ghost" @click="openTeam(true)">收到的邀请</UiButton>
          </div>
          <UiButton variant="ghost" size="sm" class="w-full justify-start text-accent hover:bg-surface-selected" @click="openCreate">
            <Plus class="w-4 h-4" />
            新建工作空间
          </UiButton>
        </div>
      </div>
    </UiPopover>

    <!-- Workspace Dialog (Refactored) -->
    <UiDialog :open="dialogVisible" title="创建工作空间" size="compact" body-preset="dense" @update:open="dialogVisible = $event">
      <div class="flex h-full min-h-0 flex-col gap-5">
        <UiFormField label="空间名称" required :error="errors.name"><template #default="field"><UiInput v-model="form.name" placeholder="给工作空间起个响亮的名字" required :input-id="field.inputId" :described-by="field.describedBy" :invalid="field.invalid" /></template></UiFormField>
        <UiFormField class="min-h-0 flex-1" label="详细描述"><template #default="field"><UiInput v-model="form.description" type="textarea" textarea-mode="fill" placeholder="（可选）描述此工作空间的用途或归口部门" :input-id="field.inputId" :described-by="field.describedBy" /></template></UiFormField>
      </div>
      <template #footer>
        <UiButton variant="ghost" @click="dialogVisible = false">取消</UiButton>
        <UiButton variant="primary" :loading="saving" @click="handleSubmit">保存空间</UiButton>
      </template>
    </UiDialog>
    <WorkspaceCollaborationDialog v-if="teamOpen" v-model:open="teamOpen" :space="inbox ? null : currentWorkspace" />
    <ArchivedWorkspacesDialog v-model="archivedDialogVisible" :current-workspace-id="currentWorkspaceId"
      @restored="handleWorkspaceListUpdated" />
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, onUnmounted, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Archive, Check, ChevronDown, LayoutGrid, Plus } from '@lucide/vue'

import { createWorkspace, listWorkspaces, touchWorkspace, updateWorkspace } from '@/api/catalog'
import { getErrorMessage } from '@/api/http'
import type { WorkspaceItem } from '@/types/api'
import { createConfirm, Message } from '@/utils/message'
import { reportClientError } from '@/utils/client-logger'
import WorkspaceCollaborationDialog from '@/components/nav/WorkspaceCollaborationDialog.vue'
import { roleLabels } from '@/api/membership'
import ArchivedWorkspacesDialog from '@/components/nav/ArchivedWorkspacesDialog.vue'
import { UiButton, UiDialog, UiFormField, UiIconButton, UiInput, UiPopover } from '@/components/ui'
import { buildWorkspaceHomePath } from '@/utils/workspace-routes'

const route = useRoute()
const router = useRouter()

const props = withDefaults(defineProps<{
  prominent?: boolean
}>(), {
  prominent: false,
})

const workspaces = ref<WorkspaceItem[]>([])
const dropdownVisible = ref(false)
const dialogVisible = ref(false)
const saving = ref(false)
const archivedDialogVisible = ref(false)
const archivingWorkspaceId = ref<number | null>(null)

const form = reactive({
  name: '',
  description: '',
})

const errors = reactive({
  name: '',
})

const currentWorkspaceId = computed(() => {
  const idStr = route.params.workspaceId as string
  return idStr ? parseInt(idStr, 10) : null
})

const filters = { all: '全部', owned: '我拥有', joined: '我加入' }
const filter = ref<keyof typeof filters>('all')
const search = ref('')
const teamOpen = ref(false)
const inbox = ref(false)
const activeWorkspaces = computed(() => workspaces.value.filter(item => {
  if (item.status !== 'active' || (filter.value !== 'all' && (item.my_role === 'owner') !== (filter.value === 'owned'))) return false
  return [item.name, item.code, item.owner_summary?.username, item.owner_summary?.display_name]
    .some(text => text?.toLowerCase().includes(search.value.trim().toLowerCase()))
}))

/** 弹窗与切换下拉互斥，保证焦点始终归当前弹窗。 */
function openTeam(received: boolean) {
  inbox.value = received
  closeDropdown()
  teamOpen.value = true
}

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
 * 加载所有工作空间列表
 */
let requestSequence = 0
async function fetchWorkspaces() {
  const sequence = ++requestSequence
  try {
    const items: WorkspaceItem[] = []
    for (let page = 1; ; page++) {
      const res = await listWorkspaces({ page, page_size: 100, status: 'active', sort_by: 'last_opened_at', sort_order: 'desc' })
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
  fetchWorkspaces()
  window.addEventListener('workspace-list-updated', fetchWorkspaces)
  window.addEventListener('workspace-access-updated', fetchWorkspaces)
})

onUnmounted(() => {
  window.removeEventListener('workspace-list-updated', fetchWorkspaces)
  window.removeEventListener('workspace-access-updated', fetchWorkspaces)
})

/**
 * 关闭下拉菜单
 */
function closeDropdown() {
  dropdownVisible.value = false
}

/**
 * 切换当前选中的工作空间
 * @param id 工作空间 ID
 */
function handleSwitch(id: number) {
  closeDropdown()
  if (id !== currentWorkspaceId.value) {
    touchWorkspace(id).then(() => fetchWorkspaces())
    router.push({ path: buildWorkspaceHomePath(id) })
  }
}

/**
 * 打开创建工作空间的对话框
 */
function openCreate() {
  closeDropdown()
  form.name = ''
  form.description = ''
  errors.name = ''
  dialogVisible.value = true
}

/**
 * 打开归档工作空间列表弹窗。
 */
function openArchivedDialog() {
  closeDropdown()
  archivedDialogVisible.value = true
}

/**
 * 提交保存新建工作空间表单。
 */
async function handleSubmit() {
  if (!form.name) {
    errors.name = '请输入空间名称'
    return
  }
  errors.name = ''

  saving.value = true
  try {
    const workspace = await createWorkspace({ name: form.name, description: form.description || null, status: 'active' })
    Message.success('工作空间创建成功。')
    dialogVisible.value = false
    await fetchWorkspaces()
    void router.push({ path: buildWorkspaceHomePath(workspace.id) })
  } catch (error) {
    Message.error(getErrorMessage(error, '保存失败。'))
  } finally {
    saving.value = false
  }
}

/**
 * 归档指定工作空间，并在成功后刷新当前可见列表。
 * @param workspace 目标工作空间
 */
async function handleArchiveWorkspace(workspace: WorkspaceItem) {
  const confirmed = await createConfirm(
    `归档会暂停所有成员的访问，撤回邀请并停止在途任务。确定归档「${workspace.name}」吗？`,
    '归档工作空间',
  )
  if (!confirmed) {
    return
  }

  archivingWorkspaceId.value = workspace.id
  try {
    await updateWorkspace(workspace.id, { status: 'archived' })
    Message.success('工作空间已归档。')
    if (workspace.id === currentWorkspaceId.value) await router.replace('/')
    await fetchWorkspaces()
  } catch (error) {
    Message.error(getErrorMessage(error, '归档工作空间失败。'))
  } finally {
    archivingWorkspaceId.value = null
  }
}

/**
 * 归档工作空间列表发生变化后，刷新下拉中的工作空间状态。
 */
async function handleWorkspaceListUpdated() {
  await fetchWorkspaces()
}

</script>
