<!-- 文件功能：展示并编辑三个核心能力用途（内容助手、图片理解、图片生成）的槽位绑定。 -->
<template>
  <section class="rounded-ui-xl border border-border bg-surface p-5 shadow-xs space-y-4">
    <header class="flex flex-wrap items-center justify-between gap-3 border-b border-border-muted pb-3">
      <div>
        <h2 class="text-base font-bold text-text-strong">{{ sectionTitle }}</h2>
        <p class="mt-0.5 text-xs text-text-muted">{{ sectionDescription }}</p>
      </div>
      <div class="flex items-center gap-2">
        <span class="rounded-ui-md border border-border bg-canvas px-3 py-1.5 text-xs font-semibold text-text-secondary">
          内容助手：{{ slotBindings?.agent_coordinator?.model_name || '未绑定' }}
        </span>
      </div>
    </header>

    <div class="overflow-x-auto rounded-ui-lg border border-border">
      <table class="w-full min-w-[820px] table-fixed text-left text-sm">
        <thead class="bg-canvas text-xs font-semibold text-text-muted">
          <tr>
            <th class="w-36 px-4 py-3 whitespace-nowrap">能力用途</th>
            <th class="px-4 py-3 whitespace-nowrap">当前绑定模型</th>
            <th class="w-28 px-4 py-3 whitespace-nowrap">来源</th>
            <th class="w-24 px-4 py-3 whitespace-nowrap">状态</th>
            <th class="w-[360px] px-4 py-3 whitespace-nowrap">切换模型</th>
          </tr>
        </thead>
        <tbody class="divide-y divide-border-muted bg-surface">
          <tr v-for="row in rows" :key="row.slot">
            <td class="px-4 py-3.5 align-top">
              <p class="font-semibold text-text-strong whitespace-nowrap">{{ row.label }}</p>
              <p class="mt-0.5 text-[11px] text-text-muted">{{ row.hint }}</p>
            </td>
            <td class="px-4 py-3.5 align-top">
              <p class="truncate font-semibold text-text">{{ row.binding?.model_name || '未绑定模型' }}</p>
              <p class="mt-0.5 truncate text-xs text-text-muted">
                {{ row.binding?.provider_name || '—' }}
                <span v-if="row.binding?.model_id"> · {{ row.binding.model_id }}</span>
              </p>
              <p
                v-if="row.binding && !row.binding.binding_ready && row.binding.unavailable_reason && row.binding.model_config_id"
                class="mt-1 text-xs text-warning-strong"
              >
                {{ row.binding.unavailable_reason }}
              </p>
            </td>
            <td class="px-4 py-3.5 align-top text-xs font-semibold text-text-secondary whitespace-nowrap">
              {{ resolveSourceLabel(row.binding) }}
            </td>
            <td class="px-4 py-3.5 align-top whitespace-nowrap">
              <UiBadge :tone="row.binding?.binding_ready ? 'success' : 'warning'" size="sm">
                {{ row.binding?.binding_ready ? '可用' : '待配置' }}
              </UiBadge>
            </td>
            <td class="px-4 py-3 align-middle">
              <div class="flex items-center gap-2">
                <UiCombobox
                  class="min-w-0 flex-1"
                  :model-value="drafts[row.slot] ?? null"
                  :options="row.options"
                  clearable
                  size="compact"
                  :placeholder="row.placeholder"
                  @update:model-value="handleDraftChange(row.slot, $event)"
                />
                <UiButton
                  size="sm"
                  :loading="savingSlot === row.slot"
                  :disabled="savingSlot !== null && savingSlot !== row.slot"
                  @click="handleSave(row.slot)"
                >
                  保存
                </UiButton>
              </div>
            </td>
          </tr>
        </tbody>
      </table>
    </div>

    <div
      v-if="chatModels.length === 0 && imageModels.length === 0"
      class="rounded-ui-lg border border-warning-border bg-warning-muted px-4 py-3 text-xs font-medium text-warning-strong"
    >
      还没有可绑定模型，请先在下方点击「添加连接」并勾选需要启用的模型。
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, reactive, watch } from 'vue'

import { UiBadge, UiButton, UiCombobox } from '@/components/ui'
import type { SelectOption } from '@/components/ui/select'
import type {
  AiLlmConfigScope,
  ChatBindingItem,
  ChatModelConfigItem,
  ImageBindingItem,
  ImageModelConfigItem,
} from '@/api/model-config'
import type { ModelSlotKey } from './model-workspace-types'

interface SlotBindingsMap {
  agent_coordinator: ChatBindingItem
  image_understanding: ChatBindingItem
  image_generation: ImageBindingItem
}

const props = defineProps<{
  scope: AiLlmConfigScope
  slotBindings: SlotBindingsMap | null
  chatModels: ChatModelConfigItem[]
  imageModels: ImageModelConfigItem[]
  savingSlot: ModelSlotKey | null
}>()

const emit = defineEmits<{
  saveSlot: [slot: ModelSlotKey, modelConfigId: number | null]
}>()

const drafts = reactive<Record<ModelSlotKey, number | null>>({
  agent_coordinator: null,
  image_understanding: null,
  image_generation: null,
})

/** 计算槽位切换框草稿初始值；个人作用域继承全局时置空，避免把全局 ID 写入个人绑定。 */
function resolveDraftModelId(binding: ChatBindingItem | ImageBindingItem | null | undefined): number | null {
  if (!binding || !binding.model_config_id) return null
  if (props.scope === 'personal' && binding.inherited_from_global) return null
  return binding.model_config_id
}

watch(
  () => props.slotBindings,
  (bindings) => {
    if (!bindings) return
    drafts.agent_coordinator = resolveDraftModelId(bindings.agent_coordinator)
    drafts.image_understanding = resolveDraftModelId(bindings.image_understanding)
    drafts.image_generation = resolveDraftModelId(bindings.image_generation)
  },
  { immediate: true, deep: true },
)

const sectionTitle = computed(() => (props.scope === 'global' ? '平台全局默认用途' : '核心能力用途'))
const sectionDescription = computed(() => (
  props.scope === 'global'
    ? '普通用户未单独配置个人用途时，将自动继承以下全局默认模型。'
    : '为智能体分别绑定内容助手、图片理解与图片生成模型，个人配置优先于全局默认。'
))

const selectableChatModels = computed(() => (
  props.chatModels.filter(item => item.status === 'active' && (props.scope === 'personal' ? item.scope === 'personal' : item.scope === 'global'))
))
const selectableImageModels = computed(() => (
  props.imageModels.filter(item => item.status === 'active' && (props.scope === 'personal' ? item.scope === 'personal' : item.scope === 'global'))
))

function toChatOptions(models: ChatModelConfigItem[]): SelectOption[] {
  return models.map(item => ({
    value: item.id,
    label: `${item.name}（${item.model_id}）`,
    description: `${item.provider_name} · ${item.scope === 'global' ? '全局' : '个人'}`,
    keywords: [item.name, item.model_id, item.provider_name],
  }))
}

/** 返回槽位下拉框占位提示文案。 */
function resolvePlaceholder(binding: ChatBindingItem | ImageBindingItem | null | undefined): string {
  if (props.scope === 'personal' && binding?.inherited_from_global) {
    return '继承全局默认（可选个人模型覆盖）'
  }
  return '选择模型'
}

const rows = computed(() => [
  {
    slot: 'agent_coordinator' as const,
    label: '内容助手',
    hint: '对话、页面/组件代码生成与工具调用',
    binding: props.slotBindings?.agent_coordinator ?? null,
    placeholder: resolvePlaceholder(props.slotBindings?.agent_coordinator),
    options: toChatOptions(selectableChatModels.value.filter(item => Boolean(item.capability?.supports_tool_call))),
  },
  {
    slot: 'image_understanding' as const,
    label: '图片理解',
    hint: '页面截图诊断与参考图视觉分析',
    binding: props.slotBindings?.image_understanding ?? null,
    placeholder: resolvePlaceholder(props.slotBindings?.image_understanding),
    options: toChatOptions(selectableChatModels.value.filter(item => Boolean(item.capability?.supports_image_input))),
  },
  {
    slot: 'image_generation' as const,
    label: '图片生成',
    hint: '按提示词生成或编辑素材图片',
    binding: props.slotBindings?.image_generation ?? null,
    placeholder: resolvePlaceholder(props.slotBindings?.image_generation),
    options: selectableImageModels.value.map(item => ({
      value: item.id,
      label: `${item.name}（${item.model_id}）`,
      description: `${item.provider_name} · ${item.scope === 'global' ? '全局' : '个人'}`,
      keywords: [item.name, item.model_id, item.provider_name],
    })),
  },
])

function resolveSourceLabel(binding: ChatBindingItem | ImageBindingItem | null): string {
  if (!binding || !binding.model_config_id) return '未绑定'
  if (props.scope === 'global') return '全局默认'
  return binding.inherited_from_global ? '继承全局' : '个人配置'
}

function handleDraftChange(slot: ModelSlotKey, value: string | number | (string | number)[] | null) {
  if (Array.isArray(value)) return
  drafts[slot] = value === null || value === '' ? null : Number(value)
}

function handleSave(slot: ModelSlotKey) {
  emit('saveSlot', slot, drafts[slot] ?? null)
}
</script>
