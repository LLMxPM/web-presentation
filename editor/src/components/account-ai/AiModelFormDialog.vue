<!-- 文件功能：单模型详情查看与新建/编辑弹窗，同范围关联连接并展示服务端计算的预算与推理能力。 -->
<template>
  <UiDialog
    :open="open"
    size="wide"
    :title="dialogTitle"
    :description="mode === 'detail' ? '查看模型客观规格、服务端有效预算与推理策略控制范围。' : '在当前作用域内配置模型名称、所属连接与高级运行参数。'"
    @update:open="emit('update:open', $event)"
  >
    <div class="space-y-5">
      <!-- 详情查看模式 -->
      <template v-if="mode === 'detail' && model">
        <dl class="grid grid-cols-1 gap-3 rounded-ui-lg border border-border bg-canvas/40 p-4 text-sm sm:grid-cols-2">
          <div>
            <dt class="text-xs text-text-muted">模型名称</dt>
            <dd class="mt-0.5 font-semibold text-text-strong">{{ model.name }}</dd>
          </div>
          <div>
            <dt class="text-xs text-text-muted">模型 ID</dt>
            <dd class="mt-0.5 font-mono text-xs text-text-secondary">{{ model.model_id }}</dd>
          </div>
          <div>
            <dt class="text-xs text-text-muted">所属连接 / 厂商</dt>
            <dd class="mt-0.5 font-medium text-text">{{ model.provider_name }}（{{ model.provider_key }}）</dd>
          </div>
          <div>
            <dt class="text-xs text-text-muted">作用域 / 状态</dt>
            <dd class="mt-0.5 flex items-center gap-1.5">
              <UiBadge tone="neutral" size="sm">{{ model.scope === 'global' ? '全局' : '个人' }}</UiBadge>
              <UiBadge :tone="model.status === 'active' ? 'success' : 'warning'" size="sm">
                {{ model.status === 'active' ? '已启用' : '已停用' }}
              </UiBadge>
            </dd>
          </div>
        </dl>

        <!-- 聊天模型：展示服务端 effective_budget 与 reasoning_choices -->
        <template v-if="domain === 'chat' && chatModelDetail">
          <div class="rounded-ui-lg border border-border bg-surface p-4 space-y-3">
            <h3 class="text-sm font-semibold text-text-strong">服务端计算预算与上下文策略</h3>
            <dl class="grid grid-cols-2 gap-3 text-xs sm:grid-cols-4">
              <div>
                <dt class="text-text-muted">接入协议</dt>
                <dd class="mt-0.5 font-mono font-semibold text-text">{{ chatModelDetail.protocol_key }}</dd>
              </div>
              <div>
                <dt class="text-text-muted">模型上下文窗口</dt>
                <dd class="mt-0.5 font-mono font-semibold text-text">{{ formatTokenCompact(chatModelDetail.effective_budget.context_tokens) }}</dd>
              </div>
              <div>
                <dt class="text-text-muted">有效输入上限</dt>
                <dd class="mt-0.5 font-mono font-semibold text-text">{{ formatTokenCompact(chatModelDetail.effective_budget.input_tokens) }}</dd>
              </div>
              <div>
                <dt class="text-text-muted">单轮输出上限</dt>
                <dd class="mt-0.5 font-mono font-semibold text-text">{{ formatTokenCompact(chatModelDetail.effective_budget.request_output_tokens) }}</dd>
              </div>
              <div>
                <dt class="text-text-muted">历史压缩触发阈值</dt>
                <dd class="mt-0.5 font-mono font-medium text-text-secondary">{{ formatTokenCompact(chatModelDetail.effective_budget.compression_trigger_tokens) }}</dd>
              </div>
              <div>
                <dt class="text-text-muted">压缩目标大小</dt>
                <dd class="mt-0.5 font-mono font-medium text-text-secondary">{{ formatTokenCompact(chatModelDetail.effective_budget.compression_target_tokens) }}</dd>
              </div>
              <div class="col-span-2">
                <dt class="text-text-muted">核心能力标记</dt>
                <dd class="mt-1 flex flex-wrap gap-1">
                  <UiBadge :tone="chatModelDetail.capability?.supports_tool_call ? 'info' : 'neutral'" size="sm">
                    Tool Call：{{ chatModelDetail.capability?.supports_tool_call ? '支持' : '不支持' }}
                  </UiBadge>
                  <UiBadge :tone="chatModelDetail.capability?.supports_image_input ? 'success' : 'neutral'" size="sm">
                    图片输入：{{ chatModelDetail.capability?.supports_image_input ? '支持' : '不支持' }}
                  </UiBadge>
                </dd>
              </div>
            </dl>
          </div>

          <div class="rounded-ui-lg border border-border bg-surface p-4 space-y-2">
            <h3 class="text-sm font-semibold text-text-strong">推理模式与参数控制</h3>
            <div class="flex flex-wrap items-center gap-2 text-xs">
              <UiBadge :tone="chatModelDetail.reasoning_choices.supported ? 'accent' : 'neutral'" size="sm">
                {{ chatModelDetail.reasoning_choices.supported ? '支持推理控制' : '仅自动模式' }}
              </UiBadge>
              <span v-if="chatModelDetail.reasoning_choices.effort_options.length > 0" class="text-text-secondary">
                可选档位：{{ chatModelDetail.reasoning_choices.effort_options.join(' / ') }}
              </span>
              <span v-if="chatModelDetail.reasoning_choices.budget_min !== null && chatModelDetail.reasoning_choices.budget_min !== undefined" class="text-text-secondary">
                思考预算范围：{{ chatModelDetail.reasoning_choices.budget_min }} ~ {{ chatModelDetail.reasoning_choices.budget_max }}
              </span>
            </div>
          </div>
        </template>

        <!-- 图片模型：展示图片生成注册表能力 -->
        <template v-else-if="domain === 'image' && imageModelDetail">
          <div class="rounded-ui-lg border border-border bg-surface p-4 space-y-2 text-xs">
            <h3 class="text-sm font-semibold text-text-strong">图片模型能力规格</h3>
            <div class="grid grid-cols-2 gap-3 sm:grid-cols-3">
              <div>
                <span class="text-text-muted">支持操作：</span>
                <span class="font-medium text-text">{{ (imageModelDetail.capability?.operations as string[] | undefined)?.join(', ') || 'generate' }}</span>
              </div>
              <div>
                <span class="text-text-muted">支持蒙版：</span>
                <span class="font-medium text-text">{{ imageModelDetail.capability?.supports_mask ? '是' : '否' }}</span>
              </div>
              <div>
                <span class="text-text-muted">最大参考图数：</span>
                <span class="font-medium text-text">{{ imageModelDetail.capability?.max_reference_images ?? 0 }}</span>
              </div>
            </div>
          </div>
        </template>
      </template>

      <!-- 新建 / 编辑模式 -->
      <template v-else>
        <div class="grid gap-4 sm:grid-cols-2">
          <UiFormField v-if="mode === 'create' && initialProviderId === null" label="模型类型" v-slot="field">
            <UiSelect
              :id="field.inputId"
              :aria-describedby="field.describedBy"
              v-model="selectedDomain"
              :options="domainOptions"
            />
          </UiFormField>

          <UiFormField
            label="所属连接"
            required
            description="个人模型只能绑定个人连接，不能引用全局连接"
            v-slot="field"
          >
            <UiSelect
              :id="field.inputId"
              :aria-describedby="field.describedBy"
              v-model="providerConfigId"
              :options="providerSelectOptions"
              placeholder="选择同范围连接"
            />
          </UiFormField>

          <UiFormField label="模型名称" required v-slot="field">
            <UiInput
              :input-id="field.inputId"
              :described-by="field.describedBy"
              v-model="form.name"
              placeholder="例如：GPT-4.1 Mini"
            />
          </UiFormField>

          <UiFormField v-if="mode === 'edit'" label="模型状态" v-slot="field">
            <UiSelect
              :id="field.inputId"
              :aria-describedby="field.describedBy"
              v-model="form.status"
              :options="statusOptions"
            />
          </UiFormField>
        </div>

        <UiFormField
          label="模型标识 (Model ID)"
          required
          :description="selectedDomain === 'chat' ? '仅允许从所选供应商对应的 Models.dev 目录中选择' : '从生图模型目录选择；若允许自定义可直接手填'"
          v-slot="field"
        >
          <div class="space-y-2">
            <UiCombobox
              :id="field.inputId"
              :aria-describedby="field.describedBy"
              :model-value="form.model_id || null"
              :options="modelIdOptions"
              placeholder="搜索或选择模型 ID"
              @update:model-value="handleModelSelect"
            />
            <UiInput
              v-if="selectedDomain === 'image' && allowCustomImageModelId"
              v-model="form.model_id"
              placeholder="或直接输入自定义生图模型 ID"
            />
          </div>
        </UiFormField>

        <InspectorSection title="高级参数与能力覆盖" description="非必要不建议修改；所有覆盖仅以 JSON 对象提交给服务端校验。">
          <div class="space-y-3">
            <UiFormField label="高级请求参数 (advanced_config)" v-slot="field">
              <UiInput
                type="textarea"
                :input-id="field.inputId"
                :described-by="field.describedBy"
                v-model="advancedConfigText"
                :rows="4"
                class="font-mono text-xs"
                placeholder="{}"
              />
            </UiFormField>

            <UiFormField v-if="selectedDomain === 'chat'" label="能力覆盖 (capability_override)" v-slot="field">
              <UiInput
                type="textarea"
                :input-id="field.inputId"
                :described-by="field.describedBy"
                v-model="capabilityOverrideText"
                :rows="3"
                class="font-mono text-xs"
                placeholder="{}"
              />
            </UiFormField>
          </div>
        </InspectorSection>

        <p v-if="validationError" class="text-xs font-medium text-danger-strong">{{ validationError }}</p>
      </template>
    </div>

    <template #footer>
      <template v-if="mode === 'detail'">
        <UiButton variant="ghost" @click="emit('update:open', false)">关闭</UiButton>
        <UiButton v-if="model?.editable" variant="primary" @click="emit('switchToEdit')">编辑模型</UiButton>
      </template>
      <template v-else>
        <UiButton variant="ghost" :disabled="saving" @click="emit('update:open', false)">取消</UiButton>
        <UiButton variant="primary" :loading="saving" @click="handleSubmit">
          {{ mode === 'create' ? '创建模型' : '保存模型' }}
        </UiButton>
      </template>
    </template>
  </UiDialog>
</template>

<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'

import InspectorSection from '@/components/patterns/InspectorSection.vue'
import { UiBadge, UiButton, UiCombobox, UiDialog, UiFormField, UiInput, UiSelect } from '@/components/ui'
import type { SelectOption } from '@/components/ui/select'
import type {
  AiLlmConfigScope,
  ChatModelCatalogItem,
  ChatModelConfigCreate,
  ChatModelConfigItem,
  ChatModelConfigUpdate,
  ChatProviderConfigItem,
  ImageModelConfigCreate,
  ImageModelConfigItem,
  ImageModelConfigUpdate,
  ImageProviderCatalogItem,
  ImageProviderConfigItem,
} from '@/api/model-config'
import {
  formatTokenCompact,
  normalizeImageRegistrySpecs,
  parseJsonObjectInput,
  type ModelDomain,
} from './model-workspace-types'

const props = defineProps<{
  open: boolean
  mode: 'detail' | 'create' | 'edit'
  domain: ModelDomain
  scope: AiLlmConfigScope
  model: ChatModelConfigItem | ImageModelConfigItem | null
  initialProviderId: number | null
  chatProviders: ChatProviderConfigItem[]
  imageProviders: ImageProviderConfigItem[]
  imageCatalogProviders: ImageProviderCatalogItem[]
  fetchChatCatalogModels: (providerKey: string, query?: string) => Promise<ChatModelCatalogItem[]>
  saving: boolean
}>()

const emit = defineEmits<{
  'update:open': [open: boolean]
  switchToEdit: []
  submit: [payload: {
    domain: ModelDomain
    id: number | null
    body: ChatModelConfigCreate | ChatModelConfigUpdate | ImageModelConfigCreate | ImageModelConfigUpdate
  }]
}>()

const selectedDomain = ref<ModelDomain>('chat')
const providerConfigId = ref<number | null>(null)
const chatCatalogModels = ref<ChatModelCatalogItem[]>([])
const advancedConfigText = ref('{}')
const capabilityOverrideText = ref('{}')
const validationError = ref('')

const form = reactive({
  name: '',
  model_id: '',
  status: 'active' as 'active' | 'archived',
})

const domainOptions: SelectOption[] = [
  { label: '聊天模型', value: 'chat' },
  { label: '图片生成', value: 'image' },
]

const statusOptions: SelectOption[] = [
  { label: '启用 (Active)', value: 'active' },
  { label: '停用 (Archived)', value: 'archived' },
]

const dialogTitle = computed(() => {
  const scopePrefix = props.scope === 'global' ? '全局' : ''
  if (props.mode === 'detail') return props.model?.name ?? '模型详情'
  if (props.mode === 'create') return `新建${scopePrefix}模型`
  return `编辑${scopePrefix}模型`
})

const chatModelDetail = computed(() => (
  props.domain === 'chat' ? (props.model as ChatModelConfigItem | null) : null
))
const imageModelDetail = computed(() => (
  props.domain === 'image' ? (props.model as ImageModelConfigItem | null) : null
))

// 同作用域校验：新建/编辑模型只允许关联同作用域、可编辑的连接
const scopedProviders = computed<Array<ChatProviderConfigItem | ImageProviderConfigItem>>(() => {
  const list = selectedDomain.value === 'chat' ? props.chatProviders : props.imageProviders
  return list.filter((item) => {
    if (item.scope !== props.scope || !item.editable) return false
    if (props.mode === 'create') return item.status === 'active'
    return item.status === 'active' || item.id === providerConfigId.value
  })
})

const providerSelectOptions = computed<SelectOption[]>(() => (
  scopedProviders.value.map(item => ({
    label: `${item.name}（${item.provider_name}）${item.status === 'archived' ? ' [已停用]' : ''}`,
    value: item.id,
  }))
))

const activeProvider = computed(() => (
  scopedProviders.value.find(item => item.id === providerConfigId.value) ?? null
))

const imageSpecsForProvider = computed(() => {
  if (selectedDomain.value !== 'image' || !activeProvider.value) return []
  const catalog = props.imageCatalogProviders.find(item => item.provider_key === activeProvider.value?.provider_key)
  return catalog ? normalizeImageRegistrySpecs(catalog.models) : []
})

const allowCustomImageModelId = computed(() => (
  imageSpecsForProvider.value.some(spec => spec.allow_custom_model_id)
))

const modelIdOptions = computed<SelectOption[]>(() => {
  if (selectedDomain.value === 'chat') {
    return chatCatalogModels.value.map(item => ({
      value: item.model_id,
      label: `${item.name}（${item.model_id}）`,
      description: item.context_tokens ? `上下文 ${formatTokenCompact(item.context_tokens)}` : item.protocol_key,
      keywords: [item.model_id, item.name],
    }))
  }
  return imageSpecsForProvider.value.map(spec => ({
    value: spec.model_id,
    label: `${spec.label}（${spec.model_id}）`,
    description: spec.operations.join(' / '),
    keywords: [spec.model_id, spec.label],
  }))
})

async function loadCatalogForProvider(provider: ChatProviderConfigItem | ImageProviderConfigItem | null) {
  if (!provider || selectedDomain.value !== 'chat') {
    chatCatalogModels.value = []
    return
  }
  try {
    chatCatalogModels.value = await props.fetchChatCatalogModels(provider.provider_key)
  } catch {
    chatCatalogModels.value = []
  }
}

watch(
  () => [props.open, props.mode, props.domain, props.model, props.initialProviderId] as const,
  ([isOpen]) => {
    if (!isOpen) return
    validationError.value = ''
    selectedDomain.value = props.domain
    if (props.mode === 'create') {
      const initial = props.initialProviderId ?? scopedProviders.value[0]?.id ?? null
      providerConfigId.value = initial
      form.name = ''
      form.model_id = ''
      form.status = 'active'
      advancedConfigText.value = '{}'
      capabilityOverrideText.value = '{}'
    } else if (props.model) {
      providerConfigId.value = props.model.provider_config_id
      form.name = props.model.name
      form.model_id = props.model.model_id
      form.status = props.model.status === 'archived' ? 'archived' : 'active'
      advancedConfigText.value = JSON.stringify(props.model.advanced_config ?? {}, null, 2)
      capabilityOverrideText.value = props.domain === 'chat'
        ? JSON.stringify((props.model as ChatModelConfigItem).capability_override ?? {}, null, 2)
        : '{}'
    }
    if (props.mode !== 'detail') {
      void loadCatalogForProvider(activeProvider.value)
    }
  },
  { immediate: true },
)

watch(selectedDomain, () => {
  if (!props.open || props.mode !== 'create') return
  providerConfigId.value = scopedProviders.value[0]?.id ?? null
  form.model_id = ''
  void loadCatalogForProvider(activeProvider.value)
})

watch(providerConfigId, () => {
  if (!props.open || props.mode === 'detail') return
  void loadCatalogForProvider(activeProvider.value)
})

function handleModelSelect(value: string | number | (string | number)[] | null) {
  if (Array.isArray(value)) return
  const modelId = value ? String(value) : ''
  form.model_id = modelId
  if (!form.name.trim() && modelId) {
    if (selectedDomain.value === 'chat') {
      const matched = chatCatalogModels.value.find(item => item.model_id === modelId)
      form.name = matched?.name || modelId
    } else {
      const matched = imageSpecsForProvider.value.find(item => item.model_id === modelId)
      form.name = matched?.label || modelId
    }
  }
}

function handleSubmit() {
  validationError.value = ''
  if (!providerConfigId.value) {
    validationError.value = '请选择同范围的所属连接'
    return
  }
  if (!form.name.trim()) {
    validationError.value = '请填写模型名称'
    return
  }
  if (!form.model_id.trim()) {
    validationError.value = '请选择或填写模型 ID'
    return
  }

  const advParsed = parseJsonObjectInput(advancedConfigText.value, '高级请求参数')
  if (advParsed.error || !advParsed.value) {
    validationError.value = advParsed.error
    return
  }

  if (selectedDomain.value === 'chat') {
    const capParsed = parseJsonObjectInput(capabilityOverrideText.value, '能力覆盖')
    if (capParsed.error || !capParsed.value) {
      validationError.value = capParsed.error
      return
    }
    const body: ChatModelConfigCreate | ChatModelConfigUpdate = props.mode === 'create'
      ? {
          name: form.name.trim(),
          scope: props.scope,
          provider_config_id: providerConfigId.value,
          model_id: form.model_id.trim(),
          advanced_config: advParsed.value,
          capability_override: capParsed.value,
        }
      : {
          name: form.name.trim(),
          provider_config_id: providerConfigId.value,
          model_id: form.model_id.trim(),
          advanced_config: advParsed.value,
          capability_override: capParsed.value,
          status: form.status,
        }
    emit('submit', { domain: 'chat', id: props.mode === 'create' ? null : props.model?.id ?? null, body })
    return
  }

  const body: ImageModelConfigCreate | ImageModelConfigUpdate = props.mode === 'create'
    ? {
        name: form.name.trim(),
        scope: props.scope,
        provider_config_id: providerConfigId.value,
        model_id: form.model_id.trim(),
        advanced_config: advParsed.value,
      }
    : {
        name: form.name.trim(),
        provider_config_id: providerConfigId.value,
        model_id: form.model_id.trim(),
        advanced_config: advParsed.value,
        status: form.status,
      }
  emit('submit', { domain: 'image', id: props.mode === 'create' ? null : props.model?.id ?? null, body })
}
</script>
