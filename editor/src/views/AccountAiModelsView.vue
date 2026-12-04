<!-- 文件功能：个人设置 - 模型连接视图，装配个人及全局可见的模型连接工作台并支持目录同步触发。 -->
<template>
  <div class="account-ai-models-view space-y-6 pb-16">
    <SettingsPageHeader
      title="模型连接"
      description="配置个人模型连接与核心能力用途；个人模型只能关联个人连接，未单独配置时自动继承全局默认。"
    >
      <template #actions>
        <UiButton
          variant="secondary"
          size="sm"
          :loading="refreshingCatalog"
          @click="handleRefreshCatalog"
        >
          <RotateCw class="h-3.5 w-3.5" :class="{ 'animate-spin': refreshingCatalog }" />
          <span>刷新规格目录</span>
        </UiButton>
      </template>
    </SettingsPageHeader>

    <AiModelWorkspacePanel ref="workspaceRef" scope="personal" />
  </div>
</template>

<script setup lang="ts">
import { ref } from 'vue'
import { RotateCw } from '@lucide/vue'

import { getErrorMessage } from '@/api/http'
import AiModelWorkspacePanel from '@/components/account-ai/AiModelWorkspacePanel.vue'
import SettingsPageHeader from '@/components/layout/SettingsPageHeader.vue'
import { UiButton } from '@/components/ui'
import { Message } from '@/utils/message'

const workspaceRef = ref<InstanceType<typeof AiModelWorkspacePanel> | null>(null)
const refreshingCatalog = ref(false)

/** 触发服务端同步 Models.dev 规格目录并刷新本地连接工作台。 */
async function handleRefreshCatalog() {
  if (!workspaceRef.value || refreshingCatalog.value) return
  refreshingCatalog.value = true
  try {
    await workspaceRef.value.syncCatalog()
    Message.success('已触发 Models.dev 目录同步')
  } catch (err) {
    Message.error(getErrorMessage(err, '刷新模型目录失败'))
  } finally {
    refreshingCatalog.value = false
  }
}
</script>
