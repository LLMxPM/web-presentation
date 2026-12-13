<!-- 文件功能：提供统一的工作空间创建弹窗，供顶栏切换器、平台空入口和全部空间页面共用。 -->
<template>
  <UiDialog
    :open="open"
    title="创建工作空间"
    size="compact"
    body-preset="dense"
    @update:open="handleOpenChange"
  >
    <div class="flex h-full min-h-0 flex-col gap-5">
      <UiFormField label="工作空间名称" required :error="errors.name">
        <template #default="field">
          <UiInput
            v-model="form.name"
            placeholder="例如：产品演示"
            required
            :input-id="field.inputId"
            :described-by="field.describedBy"
            :invalid="field.invalid"
            @keydown.enter.prevent="handleSubmit"
          />
        </template>
      </UiFormField>

      <UiFormField class="min-h-0 flex-1" label="工作空间描述">
        <template #default="field">
          <UiInput
            v-model="form.description"
            type="textarea"
            textarea-mode="fill"
            placeholder="（可选）说明该空间的用途、团队或项目范围"
            :input-id="field.inputId"
            :described-by="field.describedBy"
          />
        </template>
      </UiFormField>
    </div>

    <template #footer>
      <UiButton variant="ghost" :disabled="saving" @click="handleOpenChange(false)">取消</UiButton>
      <UiButton variant="primary" :loading="saving" @click="handleSubmit">{{ submitLabel }}</UiButton>
    </template>
  </UiDialog>
</template>

<script setup lang="ts">
import { reactive, ref, watch } from 'vue'

import { createWorkspace } from '@/api/catalog'
import { getErrorMessage } from '@/api/http'
import { UiButton, UiDialog, UiFormField, UiInput } from '@/components/ui'
import type { WorkspaceItem } from '@/types/api'
import { Message } from '@/utils/message'

const props = withDefaults(defineProps<{
  /** 控制创建弹窗显隐。 */
  open: boolean
  /** 主提交按钮文案。 */
  submitLabel?: string
}>(), {
  submitLabel: '创建并进入',
})

const emit = defineEmits<{
  'update:open': [value: boolean]
  created: [workspace: WorkspaceItem]
}>()

const saving = ref(false)
const form = reactive({
  name: '',
  description: '',
})
const errors = reactive({
  name: '',
})

/**
 * 重置表单草稿与校验错误，确保每次打开都保持干净状态。
 */
function resetForm(): void {
  form.name = ''
  form.description = ''
  errors.name = ''
}

/**
 * 向父层同步弹窗开关状态。
 * @param value 下一个显隐布尔值
 */
function handleOpenChange(value: boolean): void {
  emit('update:open', value)
}

/**
 * 校验并提交新建工作空间请求，成功后刷新全局空间列表通知并返回新建空间。
 */
async function handleSubmit(): Promise<void> {
  if (saving.value) return
  const name = form.name.trim()
  if (!name) {
    errors.name = '请输入工作空间名称'
    return
  }

  errors.name = ''
  saving.value = true
  try {
    const workspace = await createWorkspace({
      name,
      description: form.description.trim() || null,
      status: 'active',
    })
    emit('update:open', false)
    window.dispatchEvent(new CustomEvent('workspace-list-updated'))
    Message.success('工作空间创建成功。')
    emit('created', workspace)
  } catch (error) {
    Message.error(getErrorMessage(error, '创建工作空间失败。'))
  } finally {
    saving.value = false
  }
}

watch(
  () => props.open,
  (visible) => {
    if (visible) {
      resetForm()
    }
  },
  { immediate: true },
)
</script>
