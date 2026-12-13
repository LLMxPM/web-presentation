<!-- 文件功能：提供已归档工作空间的成员清理与审计记录查看弹窗，供所有者在恢复前或归档期治理成员。 -->
<template>
  <UiDialog
    :open="open"
    :title="workspace ? `${workspace.name} · 归档空间成员与记录` : '归档空间成员与记录'"
    size="wide"
    @update:open="emit('update:open', $event)"
  >
    <div v-if="workspace" class="flex min-h-0 flex-1 flex-col gap-4 overflow-y-auto pr-1">
      <UiTabs v-model="activeTab" :items="tabItems">
        <template #members>
          <div class="pt-3">
            <WorkspaceMembersSection
              :workspace="workspace"
              archived-mode
              @member-changed="emit('member-changed')"
            />
          </div>
        </template>
        <template #events>
          <div class="pt-3">
            <WorkspaceEventsSection :workspace-id="workspace.id" />
          </div>
        </template>
      </UiTabs>
    </div>

    <template #footer>
      <UiButton variant="secondary" @click="emit('update:open', false)">关闭</UiButton>
    </template>
  </UiDialog>
</template>

<script setup lang="ts">
import { ref, watch } from 'vue'

import { UiButton, UiDialog, UiTabs } from '@/components/ui'
import WorkspaceEventsSection from '@/components/workspace/WorkspaceEventsSection.vue'
import WorkspaceMembersSection from '@/components/workspace/WorkspaceMembersSection.vue'
import type { WorkspaceItem } from '@/types/api'

const props = defineProps<{
  /** 控制弹窗显隐。 */
  open: boolean
  /** 目标已归档工作空间。 */
  workspace: WorkspaceItem | null
}>()

const emit = defineEmits<{
  'update:open': [value: boolean]
  'member-changed': []
}>()

const activeTab = ref('members')
const tabItems = [
  { label: '成员清退', value: 'members' },
  { label: '变更记录', value: 'events' },
]

watch(
  () => [props.open, props.workspace?.id] as const,
  ([visible]) => {
    if (visible) {
      activeTab.value = 'members'
    }
  },
)
</script>
