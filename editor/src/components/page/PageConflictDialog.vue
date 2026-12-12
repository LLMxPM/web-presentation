<!-- 文件功能：对照编辑起点、本地稿与服务器版本，只有用户明确决定后才更新基线。 -->
<template>
  <UiDialog :open="open" title="页面已被其他人修改" size="wide" @update:open="emit('update:open', $event)">
    <div class="flex min-h-0 flex-1 flex-col gap-3 overflow-auto text-sm">
      <p>自动保存已暂停。可以把本地稿另存为未挂路由的新页面，或核对最新内容后继续编辑。</p>
      <div class="grid min-h-0 flex-1 grid-cols-1 gap-3 md:grid-cols-3">
        <div v-for="item in columns" :key="item.label" class="flex min-h-0 flex-col gap-2">
          <strong>{{ item.label }}</strong>
          <pre tabindex="0" class="min-h-40 flex-1 overflow-auto whitespace-pre-wrap break-all rounded-ui-md border border-border p-2 font-mono text-xs">{{ item.text }}</pre>
        </div>
      </div>
    </div>
    <template #footer>
      <UiButton variant="ghost" @click="emit('update:open', false)">保留本地稿</UiButton>
      <UiButton variant="secondary" :loading="copying" @click="copyToNewPage">另存为新页</UiButton>
      <UiButton variant="primary" @click="emit('reviewed', latest)">已核对，继续编辑</UiButton>
    </template>
  </UiDialog>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import { useQueryClient } from '@tanstack/vue-query'
import { createPage } from '@/api/catalog'
import { getErrorMessage } from '@/api/http'
import { UiButton, UiDialog } from '@/components/ui'
import type { PageItem } from '@/types/api'
import { Message } from '@/utils/message'

const props = defineProps<{ open: boolean; base: PageItem; local: string; latest: PageItem }>()
const emit = defineEmits<{ 'update:open': [boolean]; reviewed: [PageItem] }>()
const client = useQueryClient()
const copying = ref(false)
const columns = computed(() => [
  { label: `起点 v${props.base.current_version_no}`, text: props.base.page_content },
  { label: '本地草稿', text: props.local },
  { label: `最新 v${props.latest.current_version_no}`, text: props.latest.page_content },
])

/** 新页保留原项目归属，禁止覆盖原始页或自动加入路由。 */
async function copyToNewPage() {
  if (copying.value) return
  copying.value = true
  try {
    const page = await createPage({ title: props.base.title.slice(0, 80) + '（副本）', file_type: props.base.file_type,
      workspace_id: props.base.workspace_id, project_id: props.base.project_id, page_content: props.local, status: 'active' })
    await client.invalidateQueries({ queryKey: ['pages-by-project', page.project_id] })
    Message.success(`已另存为 ${page.title}`)
    emit('update:open', false)
  } catch (error) {
    Message.error(getErrorMessage(error, '另存失败，本地稿仍保留。'))
  } finally {
    copying.value = false
  }
}
</script>
