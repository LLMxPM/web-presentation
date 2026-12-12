<!-- 文件功能：仅向平台管理员展示停用所有者已有的可移交空间和合格接收人。 -->
<template>
  <UiDialog :open="true" title="停用账号的空间交接" size="standard" @update:open="emit('close')">
    <div class="flex min-h-0 flex-1 flex-col gap-3 overflow-y-auto text-sm">
      <p>原所有者将退出空间。仅可移交给当前启用的编辑者，管理员不会自动加入。</p>
      <UiInput v-model="reason" aria-label="交接原因" placeholder="填写交接原因，将写入变更记录" />
      <p v-if="!spaces.length">{{ message }}</p>
      <section v-for="space in spaces" :key="space.workspace_id" class="border-t border-border py-2">
        <strong>{{ space.name }} · #{{ space.workspace_id }}</strong>
        <p v-if="!space.candidates.length" class="text-text-muted">没有合格的编辑者。请先处理原账号的停用状态。</p>
        <div v-for="member in space.candidates" :key="member.user_id" class="flex items-center justify-between gap-2 py-2">
          {{ member.display_name }} · @{{ member.username }}
          <UiButton size="sm" :disabled="!reason.trim() || busy" @click="transfer(space, member)">移交</UiButton>
        </div>
      </section>
    </div>
    <template #footer><UiButton variant="secondary" @click="emit('close')">关闭</UiButton></template>
  </UiDialog>
</template>
<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { getErrorMessage } from '@/api/http'
import { membership } from '@/api/membership'
import { UiButton, UiDialog, UiInput } from '@/components/ui'
import type { MemberItem, RecoveryItem } from '@/types/api.generated'
import { createConfirm, Message } from '@/utils/message'

const props = defineProps<{ uid: number }>()
const emit = defineEmits<{ close: [] }>()
const spaces = ref<RecoveryItem[]>([])
const reason = ref('')
const busy = ref(false)
const message = ref('加载中…')
onMounted(load)

/** 只加载交接摘要，不读取私人内容。 */
async function load() {
  try {
    spaces.value = await membership.recoverable(props.uid)
    message.value = '该账号未持有工作空间。'
  } catch (error) { message.value = getErrorMessage(error) }
}

/** 请求携带原所有者、接收人的成员版本和明确的交接原因。 */
async function transfer(space: RecoveryItem, member: MemberItem) {
  const note = reason.value.trim()
  if (!note || busy.value || !await createConfirm(`将「${space.name}」移交给 @${member.username}，并移除原所有者？`, '确认应急交接')) return
  busy.value = true
  try {
    await membership.recover(props.uid, space, member, note)
    Message.success('交接完成')
    window.dispatchEvent(new Event('workspace-list-updated'))
    await load()
  } catch (error) { Message.error(getErrorMessage(error)) }
  finally { busy.value = false }
}
</script>
