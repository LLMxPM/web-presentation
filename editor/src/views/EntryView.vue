<!-- 文件功能：平台根入口，自动进入近期工作空间，并为无启用工作空间的用户提供创建、邀请与恢复归档引导。 -->
<template>
  <div class="flex h-full min-h-[28rem] items-center justify-center px-4">
    <DataState
      class="w-full max-w-xl"
      :state="entryState"
      :title="entryStateTitle"
      :description="entryStateDescription"
      @retry="loadActiveWorkspace"
    >
      <template #empty>
        <div class="mt-2 flex flex-wrap items-center justify-center gap-2">
          <UiButton size="lg" @click="createDialogVisible = true">
            <template #icon>
              <Plus class="h-5 w-5" />
            </template>
            创建工作空间
          </UiButton>
          <UiButton variant="secondary" size="lg" @click="goToAllWorkspaces('invitations')">
            <Mail class="h-4 w-4" />
            <span>{{ incomingInvitationsCount > 0 ? `收到的邀请 (${incomingInvitationsCount})` : '收到的邀请' }}</span>
          </UiButton>
          <UiButton variant="ghost" size="lg" @click="goToAllWorkspaces('archived')">
            <Archive class="h-4 w-4" />
            <span>查看已归档空间</span>
          </UiButton>
        </div>
      </template>
    </DataState>

    <WorkspaceCreateDialog
      v-model:open="createDialogVisible"
      @created="handleWorkspaceCreated"
    />
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { Archive, Mail, Plus } from '@lucide/vue'

import { listWorkspaces } from '@/api/catalog'
import DataState from '@/components/patterns/DataState.vue'
import { UiButton } from '@/components/ui'
import WorkspaceCreateDialog from '@/components/workspace/WorkspaceCreateDialog.vue'
import { useIncomingInvitationsCount } from '@/composables/useIncomingInvitationsCount'
import type { WorkspaceItem } from '@/types/api'
import { reportClientError } from '@/utils/client-logger'
import {
  buildAllWorkspacesPath,
  buildWorkspaceHomePath,
  type AllWorkspacesTab,
} from '@/utils/workspace-routes'

type EntryState = 'loading' | 'empty' | 'error'

const router = useRouter()
const { incomingInvitationsCount } = useIncomingInvitationsCount()
const entryState = ref<EntryState>('loading')
const createDialogVisible = ref(false)

const entryStateTitle = computed(() => {
  if (entryState.value === 'empty') return '暂无可用的工作空间'
  if (entryState.value === 'error') return '工作空间加载失败'
  return '正在加载工作空间'
})

const entryStateDescription = computed(() => {
  if (entryState.value === 'empty') return '你可以创建一个新工作空间、查看收到的邀请，或从已归档空间中恢复。'
  if (entryState.value === 'error') return '暂时无法获取工作空间，请检查网络后重试。'
  return '正在同步权限并查找最近使用的空间。'
})

/**
 * 查询最近使用的启用工作空间；存在时直接进入，否则展示可操作的引导入口。
 */
async function loadActiveWorkspace(): Promise<void> {
  entryState.value = 'loading'
  try {
    const response = await listWorkspaces({
      page: 1,
      page_size: 1,
      status: 'active',
      sort_by: 'last_opened_at',
      sort_order: 'desc',
    })
    const workspace = response.items[0]
    if (workspace) {
      await router.replace(buildWorkspaceHomePath(workspace.id))
      return
    }
    entryState.value = 'empty'
  } catch (error) {
    entryState.value = 'error'
    reportClientError(error, { message: '获取工作空间失败，请检查网络。', component: 'EntryView' })
  }
}

/**
 * 创建工作空间成功后直接跳转到新空间首页。
 * @param workspace 新创建的工作空间
 */
function handleWorkspaceCreated(workspace: WorkspaceItem): void {
  void router.replace(buildWorkspaceHomePath(workspace.id))
}

/**
 * 跳转至顶层「全部工作空间」页面处理邀请或恢复已归档空间。
 * @param tab 目标页签
 */
function goToAllWorkspaces(tab: AllWorkspacesTab): void {
  void router.push(buildAllWorkspacesPath({ tab }))
}

onMounted(loadActiveWorkspace)
</script>
