<!-- 文件功能：新建模型连接向导弹窗，支持按领域选择目录供应商、手填或同范围复用密钥、多选目录模型并绑定默认用途。 -->
<template>
  <UiDialog
    :open="open"
    size="wide"
    title="添加模型连接"
    description="先选择模型领域与供应商接入凭据，再批量启用所需模型并可选设为默认用途。"
    @update:open="handleOpenChange"
  >
    <div class="space-y-5">
      <!-- 1. 领域与供应商 -->
      <div class="grid gap-4 sm:grid-cols-2">
        <UiFormField label="模型领域" v-slot="field">
          <UiSelect
            :id="field.inputId"
            :aria-describedby="field.describedBy"
            v-model="domain"
            :options="domainOptions"
          />
        </UiFormField>

        <UiFormField
          label="供应商"
          required
          :description="domain === 'chat' ? '仅支持平台协议白名单内的目录供应商' : '来自图片生成注册表目录'"
          v-slot="field"
        >
          <UiCombobox
            :id="field.inputId"
            :aria-describedby="field.describedBy"
            :model-value="providerKey || null"
            :options="providerOptions"
            size="compact"
            placeholder="搜索或选择供应商"
            search-placeholder="搜索供应商名称、标识或协议"
            empty-text="没有匹配的供应商"
            @update:model-value="handleProviderSelect"
          />
        </UiFormField>
      </div>

      <div class="grid gap-4 sm:grid-cols-2">
        <UiFormField label="连接名称" required description="用于区分同一厂商的多个账号或环境" v-slot="field">
          <UiInput
            :input-id="field.inputId"
            :described-by="field.describedBy"
            v-model="name"
            placeholder="例如：OpenAI 主账号"
          />
        </UiFormField>

        <template v-if="domain === 'chat'">
          <div class="sm:col-span-2 space-y-3 rounded-ui-lg border border-border bg-canvas/40 p-3.5">
            <UiFormField
              label="端点地址策略"
              description="跟随目录默认时由服务端读取目录/模型级最新地址；仅在接入自建代理、私有网关或模板地址时使用固定地址。"
            >
              <UiRadioGroup
                v-model="endpointMode"
                orientation="horizontal"
                :options="endpointModeOptions"
              />
            </UiFormField>

            <div v-if="endpointMode === 'follow_default'" class="rounded-ui-md border border-border-muted bg-surface px-3 py-2 text-xs">
              <div class="text-text-muted">当前目录默认地址</div>
              <div class="mt-0.5 break-all font-mono text-text-secondary">
                {{ currentChatProvider?.default_base_url || '使用 SDK 内置官方端点' }}
              </div>
              <p v-if="chatCatalogBaseUrlHasTemplate" class="mt-1 text-warning-strong">
                当前目录默认地址包含未展开占位符，请切换为“使用固定地址”并填写实际可访问的 Base URL。
              </p>
            </div>

            <UiFormField v-else label="固定 Base URL" required description="将按输入原值透传给协议 SDK" v-slot="field">
              <UiInput
                :input-id="field.inputId"
                :described-by="field.describedBy"
                v-model="baseUrl"
                placeholder="https://api.example.com/v1"
              />
            </UiFormField>
          </div>
        </template>

        <UiFormField v-else label="Base URL（可选）" description="留空使用供应商默认接口地址" v-slot="field">
          <UiInput
            :input-id="field.inputId"
            :described-by="field.describedBy"
            v-model="baseUrl"
            placeholder="https://api.example.com/v1"
          />
        </UiFormField>
      </div>

      <!-- 2. 认证密钥：手填或同范围复用 -->
      <div class="rounded-ui-lg border border-border bg-canvas/40 p-4 space-y-3">
        <div class="flex flex-wrap items-center justify-between gap-2">
          <span class="text-sm font-semibold text-text-strong">API 密钥配置</span>
          <UiBadge tone="neutral" size="sm">
            {{ scope === 'global' ? '全局作用域（仅管理员可见可复用）' : '个人作用域（仅可复用个人连接密钥）' }}
          </UiBadge>
        </div>

        <UiRadioGroup
          v-model="keyMode"
          orientation="horizontal"
          :options="keyModeOptions"
        />

        <UiFormField v-if="keyMode === 'manual'" label="API Key" v-slot="field">
          <UiInput
            :input-id="field.inputId"
            :described-by="field.describedBy"
            v-model="apiKey"
            type="password"
            placeholder="输入供应商 API Key"
          />
        </UiFormField>

        <UiFormField
          v-else
          label="选择同范围已有连接"
          description="密钥在服务端解密后安全复制，前端不会接触明文密钥；同厂商连接已置顶推荐。"
          v-slot="field"
        >
          <UiSelect
            :id="field.inputId"
            :aria-describedby="field.describedBy"
            v-model="selectedReuseKey"
            :options="reuseSelectOptions"
            placeholder="请选择要复用密钥的连接"
          />
        </UiFormField>
      </div>

      <!-- 3. 启用模型多选清单 -->
      <div class="rounded-ui-lg border border-border bg-surface p-4 space-y-3">
        <div class="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h3 class="text-sm font-semibold text-text-strong">勾选要启用的模型（可选）</h3>
            <p class="text-xs text-text-muted">已勾选 {{ selectedModels.length }} 个模型，稍后也可随时在连接下增删。</p>
          </div>
          <div class="flex items-center gap-2">
            <UiButton
              v-if="visibleCatalogModels.length > 0"
              variant="ghost"
              size="sm"
              @click="selectAllVisible"
            >
              全选当前结果
            </UiButton>
            <UiButton
              v-if="selectedModels.length > 0"
              variant="ghost"
              size="sm"
              @click="clearSelectedModels"
            >
              清空已选
            </UiButton>
          </div>
        </div>

        <UiInput
          v-model="modelKeyword"
          placeholder="搜索模型名称或模型 ID..."
        />

        <div v-if="loadingModels" class="py-6 text-center text-xs text-text-muted">
          正在加载该供应商可用模型目录…
        </div>
        <div
          v-else-if="visibleCatalogModels.length === 0"
          class="rounded-ui-md border border-dashed border-border py-6 text-center text-xs text-text-muted"
        >
          {{ providerKey ? '当前筛选下没有匹配的目录模型' : '请先选择供应商' }}
        </div>
        <div v-else class="max-h-56 divide-y divide-border-muted overflow-y-auto rounded-ui-md border border-border">
          <label
            v-for="item in visibleCatalogModels"
            :key="item.modelId"
            class="flex cursor-pointer items-center justify-between gap-3 px-3 py-2 text-sm hover:bg-surface-hover"
          >
            <span class="flex min-w-0 items-center gap-2.5">
              <UiCheckbox
                :model-value="isModelSelected(item.modelId)"
                @update:model-value="toggleModel(item, Boolean($event))"
              />
              <span class="min-w-0">
                <span class="block truncate font-medium text-text-strong">{{ item.name }}</span>
                <span class="block truncate font-mono text-[11px] text-text-muted">{{ item.modelId }}</span>
              </span>
            </span>
            <span class="flex shrink-0 flex-wrap items-center gap-1">
              <UiBadge v-for="badge in item.badges" :key="badge.label" :tone="badge.tone" size="sm">
                {{ badge.label }}
              </UiBadge>
            </span>
          </label>
        </div>

        <!-- 生图目录允许自定义 Model ID 时的补充入口 -->
        <div v-if="supportsCustomImageModelId" class="flex flex-wrap items-center gap-2 pt-1">
          <UiInput
            v-model="customImageModelId"
            class="min-w-[200px] flex-1"
            placeholder="或手动添加生图模型 ID（如 flux-1-dev）"
          />
          <UiButton variant="secondary" size="sm" :disabled="!customImageModelId.trim()" @click="appendCustomImageModel">
            添加自定义 ID
          </UiButton>
        </div>
      </div>

      <!-- 4. 可选设为默认能力用途 -->
      <div v-if="selectedModels.length > 0" class="rounded-ui-lg border border-border-muted bg-canvas/30 p-3.5 space-y-2">
        <p class="text-xs font-semibold text-text-secondary">创建后同步设为以下能力用途的默认模型（可选）：</p>
        <div class="flex flex-wrap items-center gap-4">
          <template v-if="domain === 'chat'">
            <label class="inline-flex items-center gap-2 text-xs text-text">
              <UiCheckbox
                :model-value="bindSlots.includes('agent_coordinator')"
                :disabled="!hasToolCallModelSelected"
                @update:model-value="toggleBindSlot('agent_coordinator', Boolean($event))"
              />
              <span>内容助手{{ hasToolCallModelSelected ? '' : '（需包含 Tool Call 模型）' }}</span>
            </label>
            <label class="inline-flex items-center gap-2 text-xs text-text">
              <UiCheckbox
                :model-value="bindSlots.includes('image_understanding')"
                :disabled="!hasVisionModelSelected"
                @update:model-value="toggleBindSlot('image_understanding', Boolean($event))"
              />
              <span>图片理解{{ hasVisionModelSelected ? '' : '（需包含图片输入模型）' }}</span>
            </label>
          </template>
          <label v-else class="inline-flex items-center gap-2 text-xs text-text">
            <UiCheckbox
              :model-value="bindSlots.includes('image_generation')"
              @update:model-value="toggleBindSlot('image_generation', Boolean($event))"
            />
            <span>图片生成</span>
          </label>
        </div>
      </div>

      <p v-if="validationError" class="text-xs font-medium text-danger-strong">{{ validationError }}</p>
    </div>

    <template #footer>
      <UiButton variant="ghost" :disabled="saving" @click="handleOpenChange(false)">取消</UiButton>
      <UiButton variant="primary" :loading="saving" @click="handleSubmit">
        {{ selectedModels.length > 0 ? `创建连接并启用 ${selectedModels.length} 个模型` : '创建连接' }}
      </UiButton>
    </template>
  </UiDialog>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'

import {
  UiBadge,
  UiButton,
  UiCheckbox,
  UiCombobox,
  UiDialog,
  UiFormField,
  UiInput,
  UiRadioGroup,
  UiSelect,
} from '@/components/ui'
import type { SelectModelValue, SelectOption } from '@/components/ui/select'
import type {
  AiLlmConfigScope,
  ApiKeyCopySource,
  ChatModelCatalogItem,
  ChatProviderCatalogItem,
  ImageProviderCatalogItem,
} from '@/api/model-config'
import {
  formatTokenCompact,
  normalizeImageRegistrySpecs,
  type KeyReuseCandidate,
  type ModelDomain,
  type ModelSlotKey,
} from './model-workspace-types'
import type { WizardCreateConnectionInput } from './useModelWorkspace'

interface CatalogModelOption {
  modelId: string
  name: string
  supportsToolCall: boolean
  supportsImageInput: boolean
  badges: Array<{ label: string; tone: 'accent' | 'success' | 'info' | 'neutral' }>
}

const props = defineProps<{
  open: boolean
  scope: AiLlmConfigScope
  chatCatalogProviders: ChatProviderCatalogItem[]
  imageCatalogProviders: ImageProviderCatalogItem[]
  getKeyReuseCandidates: (domain: ModelDomain, providerKey: string | null) => KeyReuseCandidate[]
  fetchChatCatalogModels: (providerKey: string, query?: string) => Promise<ChatModelCatalogItem[]>
  saving: boolean
}>()

const emit = defineEmits<{
  'update:open': [open: boolean]
  submit: [payload: WizardCreateConnectionInput]
}>()

const domain = ref<ModelDomain>('chat')
const providerKey = ref('')
const name = ref('')
const endpointMode = ref<'follow_default' | 'fixed'>('follow_default')
const baseUrl = ref('')
const keyMode = ref<'manual' | 'reuse'>('manual')
const apiKey = ref('')
const selectedReuseKey = ref('')
const modelKeyword = ref('')
const loadingModels = ref(false)
const chatCatalogModels = ref<ChatModelCatalogItem[]>([])
const selectedModelMap = ref<Record<string, CatalogModelOption>>({})
const customImageModelId = ref('')
const bindSlots = ref<ModelSlotKey[]>([])
const validationError = ref('')

const domainOptions: SelectOption[] = [
  { label: '聊天模型（对话 / 识图）', value: 'chat' },
  { label: '图片生成（生图 / 改图）', value: 'image' },
]

const providerOptions = computed<SelectOption[]>(() => {
  if (domain.value === 'chat') {
    return props.chatCatalogProviders.map(item => ({
      label: item.name,
      value: item.provider_key,
      description: `${item.provider_key} · 协议 ${item.protocol_key}`,
      keywords: [item.provider_key, item.protocol_key],
    }))
  }
  return props.imageCatalogProviders.map(item => ({
    label: item.name,
    value: item.provider_key,
    description: item.provider_key,
    keywords: [item.provider_key],
  }))
})

const reuseCandidates = computed(() => props.getKeyReuseCandidates(domain.value, providerKey.value || null))

const keyModeOptions = computed(() => [
  { label: '手动输入密钥', value: 'manual' },
  {
    label: '复用已有连接密钥',
    value: 'reuse',
    disabled: reuseCandidates.value.length === 0,
    description: reuseCandidates.value.length === 0 ? '当前范围暂无可复用的已有密钥' : undefined,
  },
])

const reuseSelectOptions = computed<SelectOption[]>(() => (
  reuseCandidates.value.map(item => ({
    label: `${item.recommended ? '[推荐] ' : ''}${item.name}（${item.domain === 'chat' ? '聊天' : '生图'} · ${item.providerName}${item.apiKeyMasked ? ` · ${item.apiKeyMasked}` : ''}）`,
    value: item.key,
  }))
))

const currentChatProvider = computed(() => (
  domain.value === 'chat'
    ? props.chatCatalogProviders.find(item => item.provider_key === providerKey.value) ?? null
    : null
))

const endpointModeOptions = [
  { label: '跟随目录默认', value: 'follow_default' },
  { label: '使用固定地址', value: 'fixed' },
]

const URL_TEMPLATE_RE = /(\$\{[^}]+\}|\{[A-Za-z0-9_.-]+\}|<[A-Za-z0-9_.-]+>)/

const chatCatalogBaseUrlHasTemplate = computed(() => (
  URL_TEMPLATE_RE.test(String(currentChatProvider.value?.default_base_url ?? ''))
))

/** 根据聊天目录默认地址和协议约束，初始化向导中的端点模式与输入框默认值。 */
function syncChatEndpointDefaults(provider: ChatProviderCatalogItem | null) {
  const defaultUrl = provider?.default_base_url ?? ''
  const needsCustomUrl = (
    Boolean(defaultUrl && URL_TEMPLATE_RE.test(defaultUrl))
    || (
      !defaultUrl
      && (provider?.protocol_key === 'openai_compatible_chat' || provider?.protocol_key === 'ollama_openai_compatible')
    )
  )
  endpointMode.value = needsCustomUrl ? 'fixed' : 'follow_default'
  baseUrl.value = needsCustomUrl ? (URL_TEMPLATE_RE.test(defaultUrl) ? '' : defaultUrl) : ''
}

const currentImageProvider = computed(() => (
  domain.value === 'image'
    ? props.imageCatalogProviders.find(item => item.provider_key === providerKey.value) ?? null
    : null
))

const imageSpecs = computed(() => (
  currentImageProvider.value ? normalizeImageRegistrySpecs(currentImageProvider.value.models) : []
))

const supportsCustomImageModelId = computed(() => (
  domain.value === 'image' && imageSpecs.value.some(spec => spec.allow_custom_model_id)
))

const catalogModelOptions = computed<CatalogModelOption[]>(() => {
  if (domain.value === 'chat') {
    return chatCatalogModels.value.map(item => {
      const supportsImageInput = Array.isArray(item.input_modalities) && item.input_modalities.includes('image')
      const supportsToolCall = Boolean(item.supports_tool_call)
      const badges: CatalogModelOption['badges'] = []
      if (supportsToolCall) badges.push({ label: 'Tool Call', tone: 'info' })
      if (supportsImageInput) badges.push({ label: '图片输入', tone: 'success' })
      if (item.supports_reasoning) badges.push({ label: '推理', tone: 'accent' })
      if (item.context_tokens) badges.push({ label: `上下文 ${formatTokenCompact(item.context_tokens)}`, tone: 'neutral' })
      return {
        modelId: item.model_id,
        name: item.name || item.model_id,
        supportsToolCall,
        supportsImageInput,
        badges,
      }
    })
  }
  const base: CatalogModelOption[] = imageSpecs.value.map(spec => ({
    modelId: spec.model_id,
    name: spec.label,
    supportsToolCall: false,
    supportsImageInput: false,
    badges: [
      { label: spec.operations.includes('edit') ? '生成 / 编辑' : '图片生成', tone: 'info' },
      ...(spec.supports_mask ? [{ label: '支持蒙版', tone: 'success' as const }] : []),
    ],
  }))
  const knownIds = new Set(base.map(item => item.modelId))
  for (const selected of Object.values(selectedModelMap.value)) {
    if (!knownIds.has(selected.modelId)) {
      base.push(selected)
    }
  }
  return base
})

const visibleCatalogModels = computed(() => {
  const kw = modelKeyword.value.trim().toLowerCase()
  if (!kw) return catalogModelOptions.value
  return catalogModelOptions.value.filter(
    item => item.name.toLowerCase().includes(kw) || item.modelId.toLowerCase().includes(kw),
  )
})

const selectedModels = computed(() => Object.values(selectedModelMap.value))
const hasToolCallModelSelected = computed(() => selectedModels.value.some(item => item.supportsToolCall))
const hasVisionModelSelected = computed(() => selectedModels.value.some(item => item.supportsImageInput))

function resetForm() {
  domain.value = 'chat'
  const defaultProvider = props.chatCatalogProviders[0] ?? null
  providerKey.value = defaultProvider?.provider_key ?? ''
  name.value = defaultProvider?.name ?? ''
  syncChatEndpointDefaults(defaultProvider)
  keyMode.value = 'manual'
  apiKey.value = ''
  selectedReuseKey.value = ''
  modelKeyword.value = ''
  selectedModelMap.value = {}
  customImageModelId.value = ''
  bindSlots.value = []
  validationError.value = ''
}

async function loadChatModelsForProvider(key: string) {
  if (!key || domain.value !== 'chat') {
    chatCatalogModels.value = []
    return
  }
  loadingModels.value = true
  try {
    chatCatalogModels.value = await props.fetchChatCatalogModels(key)
  } catch {
    chatCatalogModels.value = []
  } finally {
    loadingModels.value = false
  }
}

watch(
  () => props.open,
  (isOpen) => {
    if (!isOpen) return
    resetForm()
    if (domain.value === 'chat' && providerKey.value) {
      void loadChatModelsForProvider(providerKey.value)
    }
  },
)

watch(domain, (nextDomain) => {
  selectedModelMap.value = {}
  bindSlots.value = []
  validationError.value = ''
  keyMode.value = 'manual'
  selectedReuseKey.value = ''
  if (nextDomain === 'chat') {
    const nextProvider = props.chatCatalogProviders[0] ?? null
    providerKey.value = nextProvider?.provider_key ?? ''
    name.value = nextProvider?.name ?? ''
    syncChatEndpointDefaults(nextProvider)
    if (providerKey.value) {
      void loadChatModelsForProvider(providerKey.value)
    }
  } else {
    const nextProvider = props.imageCatalogProviders[0] ?? null
    providerKey.value = nextProvider?.provider_key ?? ''
    name.value = nextProvider?.name ?? ''
    endpointMode.value = 'fixed'
    baseUrl.value = nextProvider?.default_base_url ?? ''
    chatCatalogModels.value = []
  }
})

watch(providerKey, (nextKey, prevKey) => {
  if (!props.open || !nextKey || nextKey === prevKey) return
  selectedModelMap.value = {}
  bindSlots.value = []
  validationError.value = ''
  if (domain.value === 'chat') {
    const item = props.chatCatalogProviders.find(p => p.provider_key === nextKey) ?? null
    if (item) {
      name.value = item.name
      syncChatEndpointDefaults(item)
    }
    void loadChatModelsForProvider(nextKey)
  } else {
    const item = props.imageCatalogProviders.find(p => p.provider_key === nextKey)
    if (item) {
      name.value = item.name
      baseUrl.value = item.default_base_url ?? ''
    }
  }
  const recommended = reuseCandidates.value.find(c => c.recommended) ?? reuseCandidates.value[0]
  if (keyMode.value === 'reuse' && recommended) {
    selectedReuseKey.value = recommended.key
  }
})

watch(keyMode, (mode) => {
  if (mode === 'reuse' && !selectedReuseKey.value && reuseCandidates.value.length > 0) {
    selectedReuseKey.value = reuseCandidates.value[0].key
  }
})

function isModelSelected(modelId: string): boolean {
  return Boolean(selectedModelMap.value[modelId])
}

function toggleModel(option: CatalogModelOption, checked: boolean) {
  const next = { ...selectedModelMap.value }
  if (checked) {
    next[option.modelId] = option
  } else {
    delete next[option.modelId]
  }
  selectedModelMap.value = next
  pruneInvalidBindSlots()
}

function selectAllVisible() {
  const next = { ...selectedModelMap.value }
  for (const item of visibleCatalogModels.value) {
    next[item.modelId] = item
  }
  selectedModelMap.value = next
}

function clearSelectedModels() {
  selectedModelMap.value = {}
  bindSlots.value = []
}

function appendCustomImageModel() {
  const modelId = customImageModelId.value.trim()
  if (!modelId) return
  selectedModelMap.value = {
    ...selectedModelMap.value,
    [modelId]: {
      modelId,
      name: modelId,
      supportsToolCall: false,
      supportsImageInput: false,
      badges: [{ label: '自定义 ID', tone: 'neutral' }],
    },
  }
  customImageModelId.value = ''
}

function toggleBindSlot(slot: ModelSlotKey, checked: boolean) {
  if (checked && !bindSlots.value.includes(slot)) {
    bindSlots.value = [...bindSlots.value, slot]
  } else if (!checked) {
    bindSlots.value = bindSlots.value.filter(item => item !== slot)
  }
}

function pruneInvalidBindSlots() {
  bindSlots.value = bindSlots.value.filter((slot) => {
    if (slot === 'agent_coordinator') return hasToolCallModelSelected.value
    if (slot === 'image_understanding') return hasVisionModelSelected.value
    return selectedModels.value.length > 0
  })
}

/** 处理供应商下拉选择变更，忽略多选数组并回写选中的 providerKey。 */
function handleProviderSelect(value: SelectModelValue) {
  if (Array.isArray(value)) return
  providerKey.value = value ? String(value) : ''
}

function handleOpenChange(nextOpen: boolean) {
  emit('update:open', nextOpen)
}

function handleSubmit() {
  validationError.value = ''
  if (!providerKey.value) {
    validationError.value = '请选择供应商'
    return
  }
  if (!name.value.trim()) {
    validationError.value = '请填写连接名称'
    return
  }
  if (domain.value === 'chat' && endpointMode.value === 'fixed' && !baseUrl.value.trim()) {
    validationError.value = '使用固定地址模式时必须填写 Base URL'
    return
  }

  let copyFrom: ApiKeyCopySource | null = null
  if (keyMode.value === 'reuse') {
    const matched = reuseCandidates.value.find(item => item.key === selectedReuseKey.value)
    if (!matched) {
      validationError.value = '请选择需要复用密钥的已有连接'
      return
    }
    copyFrom = { domain: matched.domain, provider_config_id: matched.providerConfigId }
  }

  emit('submit', {
    domain: domain.value,
    name: name.value.trim(),
    providerKey: providerKey.value,
    endpointMode: domain.value === 'chat' ? endpointMode.value : 'fixed',
    baseUrl: domain.value === 'chat' && endpointMode.value === 'follow_default' ? '' : baseUrl.value.trim(),
    apiKey: keyMode.value === 'manual' ? apiKey.value.trim() : '',
    copyFrom,
    selectedModels: selectedModels.value.map(item => ({ modelId: item.modelId, name: item.name })),
    bindSlots: [...bindSlots.value],
  })
}
</script>
