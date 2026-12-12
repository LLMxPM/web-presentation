<!-- 文件功能：编辑备份时间、日周月保留份数及可选文件范围，轮询不重置未保存内容。 -->
<template>
  <form class="space-y-4 rounded-ui-lg border border-border bg-surface p-4" @submit.prevent="submit">
    <div class="flex items-center justify-between gap-3">
      <h2 class="font-semibold text-text-strong">备份策略</h2>
      <UiButton type="submit" size="sm" variant="secondary" :disabled="!dirty || disabled" :loading="saving">保存策略</UiButton>
    </div>
    <BackupPolicyFields v-model="draft" :timezone="timezone" />
  </form>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { UiButton } from '@/components/ui'
import BackupPolicyFields from './BackupPolicyFields.vue'
import type { BackupPolicy } from '@/types/api.generated'
import { createConfirm } from '@/utils/message'

const props = defineProps<{ policy: BackupPolicy; timezone: string; disabled: boolean; saving: boolean }>()
const emit = defineEmits<{ save: [policy: BackupPolicy] }>()
const draft = ref({ ...props.policy })
const dirty = computed(() => JSON.stringify(draft.value) !== JSON.stringify(props.policy))

watch(() => props.policy, (next, previous) => {
  if (JSON.stringify(draft.value) === JSON.stringify(previous)) draft.value = { ...next }
})

/** 清理策略调整必须提示会影响历史自动恢复点。 */
async function submit() {
  if (!dirty.value || props.disabled || props.saving) return
  if (draft.value.enabled && !await createConfirm('备份期间会短暂暂停写入。自动备份成功后，超出保留范围的自动恢复点将永久删除。', '确认自动备份策略')) return
  emit('save', { ...draft.value })
}
</script>
