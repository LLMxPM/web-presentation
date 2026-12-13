<!-- 文件功能：承载当前工作空间设置页，统一收口常规信息、默认主题、成员与邀请、变更记录及归档/退出操作。 -->
<template>
  <section data-testid="workspace-settings-view" class="space-y-4 pb-12">
    <PageHeader
      :icon="Settings"
      :title="workspace ? `${workspace.name} · 空间设置` : '空间设置'"
      :description="workspace?.description || '暂无工作空间描述。'"
      description-label="查看空间描述"
    >
      <template #meta>
        <UiBadge v-if="workspace" :tone="isOwner ? 'accent' : 'neutral'" size="sm">
          {{ roleLabels[workspace.my_role || ''] || '成员' }}
        </UiBadge>
        <span
          v-if="workspace"
          class="hidden rounded-ui-sm bg-surface-muted px-2 py-0.5 font-mono text-[11px] text-text-muted sm:inline-block"
        >
          {{ workspace.code }}
        </span>
      </template>

      <template #actions>
        <UiButton variant="secondary" size="md" @click="goBackHome">
          <ArrowLeft class="h-4 w-4" />
          返回空间首页
        </UiButton>
      </template>
    </PageHeader>

    <div
      v-if="workspace && workspace.my_role === 'viewer'"
      class="flex items-center gap-2 rounded-ui-lg border border-border bg-surface px-4 py-2.5 text-xs text-text-secondary"
      role="status"
    >
      <Eye class="h-4 w-4 shrink-0 text-accent" />
      <span>你当前处于只读成员身份，可查看空间设置与成员列表，或随时退出此空间。</span>
    </div>

    <DataState
      :state="dataState"
      title="无法加载工作空间设置"
      description="请检查网络或访问权限后重试。"
      @retry="workspaceQuery.refetch()"
    >
      <UiTabs
        v-if="workspace"
        :model-value="activeTab"
        :items="tabItems"
        @update:model-value="handleTabChange"
      >
        <template #general>
          <div class="pt-4">
            <WorkspaceGeneralSettingsSection
              :workspace="workspace"
              @updated="handleWorkspaceUpdated"
              @archived="handleWorkspaceArchived"
              @left="handleWorkspaceLeft"
            />
          </div>
        </template>

        <template #members>
          <div class="pt-4">
            <WorkspaceMembersSection
              :workspace="workspace"
              @ownership-transferred="handleOwnershipTransferred"
              @member-changed="handleMemberChanged"
            />
          </div>
        </template>

        <template v-if="isOwner" #events>
          <div class="pt-4">
            <WorkspaceEventsSection :workspace-id="workspace.id" />
          </div>
        </template>
      </UiTabs>
    </DataState>
  </section>
</template>

<script setup lang="ts">
import { computed, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useQuery, useQueryClient } from '@tanstack/vue-query'
import { ArrowLeft, Eye, Settings } from '@lucide/vue'

import { getWorkspace } from '@/api/catalog'
import { roleLabels } from '@/api/membership'
import DataState from '@/components/patterns/DataState.vue'
import PageHeader from '@/components/patterns/PageHeader.vue'
import { UiBadge, UiButton, UiTabs } from '@/components/ui'
import WorkspaceEventsSection from '@/components/workspace/WorkspaceEventsSection.vue'
import WorkspaceGeneralSettingsSection from '@/components/workspace/WorkspaceGeneralSettingsSection.vue'
import WorkspaceMembersSection from '@/components/workspace/WorkspaceMembersSection.vue'
import {
  buildAllWorkspacesPath,
  buildWorkspaceHomePath,
  type WorkspaceSettingsTab,
} from '@/utils/workspace-routes'

const route = useRoute()
const router = useRouter()
const queryClient = useQueryClient()

const workspaceId = computed(() => parseInt(route.params.workspaceId as string, 10))

const workspaceQuery = useQuery(
  computed(() => ({
    queryKey: ['workspace', workspaceId.value],
    queryFn: () => getWorkspace(workspaceId.value),
    enabled: Number.isFinite(workspaceId.value) && workspaceId.value > 0,
  })),
)

const workspace = computed(() => workspaceQuery.data.value ?? null)
const isOwner = computed(() => workspace.value?.my_role === 'owner')

const dataState = computed<'loading' | 'error' | 'ready'>(() => {
  if (workspaceQuery.isPending.value && !workspace.value) return 'loading'
  if (workspaceQuery.isError.value && !workspace.value) return 'error'
  return 'ready'
})

const tabItems = computed(() => [
  { label: '常规设置', value: 'general' },
  { label: '成员与邀请', value: 'members' },
  ...(isOwner.value ? [{ label: '变更记录', value: 'events' }] : []),
])

const activeTab = computed<WorkspaceSettingsTab>(() => {
  const rawTab = typeof route.query.tab === 'string' ? route.query.tab : ''
  if (rawTab === 'members') return 'members'
  if (rawTab === 'events' && isOwner.value) return 'events'
  return 'general'
})

/**
 * 同步更新设置页签 URL 查询参数。
 * @param nextTab 目标页签标识
 */
function handleTabChange(nextTab: string): void {
  const normalized: WorkspaceSettingsTab = nextTab === 'members' || (nextTab === 'events' && isOwner.value)
    ? nextTab
    : 'general'
  void router.replace({
    query: normalized === 'general' ? {} : { tab: normalized },
  })
}

/**
 * 返回当前工作空间首页。
 */
function goBackHome(): void {
  if (!Number.isFinite(workspaceId.value)) return
  void router.push(buildWorkspaceHomePath(workspaceId.value))
}

/**
 * 空间基础信息保存后同步刷新全局缓存。
 */
async function handleWorkspaceUpdated(): Promise<void> {
  await queryClient.invalidateQueries({ queryKey: ['workspace', workspaceId.value] })
}

/**
 * 成员变更后刷新当前空间详情缓存（同步成员数）。
 */
async function handleMemberChanged(): Promise<void> {
  await queryClient.invalidateQueries({ queryKey: ['workspace', workspaceId.value] })
}

/**
 * 所有权移交后刷新空间信息并回退到常规页签，避免停留在无权限的变更记录 Tab。
 */
async function handleOwnershipTransferred(): Promise<void> {
  await queryClient.invalidateQueries({ queryKey: ['workspace', workspaceId.value] })
  if (activeTab.value === 'events') {
    await router.replace({ query: {} })
  }
}

/**
 * 归档当前空间后跳转至全局「全部工作空间 → 已归档」视图，避免留在受阻深链。
 */
async function handleWorkspaceArchived(): Promise<void> {
  await queryClient.invalidateQueries({ queryKey: ['workspace', workspaceId.value] })
  await router.replace(buildAllWorkspacesPath({ tab: 'archived' }))
}

/**
 * 主动退出空间后回到根入口自动选择下一个可用空间。
 */
async function handleWorkspaceLeft(): Promise<void> {
  await queryClient.invalidateQueries({ queryKey: ['workspace', workspaceId.value] })
  await router.replace('/')
}

watch(
  () => [route.query.tab, isOwner.value] as const,
  ([rawTab, owner]) => {
    if (rawTab === 'events' && workspace.value && !owner) {
      void router.replace({ query: {} })
    }
  },
)
</script>
