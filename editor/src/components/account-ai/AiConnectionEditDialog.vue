<!-- 文件功能：模型连接详情查看与编辑弹窗，支持更新连接名称、状态、Base URL 及保留/更换/复用 API 密钥。 -->
<template>
  <UiDialog
    :open="open"
    size="standard"
    :title="dialogTitle"
    :description="mode === 'detail' ? '查看当前模型连接的基础信息与密钥状态。' : '调整连接名称、接口地址、启用状态或认证密钥。'"
    @update:open="emit('update:open', $event)"
  >
    <div v-if="provider" class="space-y-4">
      <!-- 详情查看模式 -->
      <template v-if="mode === 'detail'">
        <dl class="grid grid-cols-1 gap-3 rounded-ui-lg border border-border bg-canvas/40 p-4 text-sm sm:grid-cols-2">
          <div>
            <dt class="text-xs text-text-muted">连接名称</dt>
            <dd class="mt-0.5 font-semibold text-text-strong">{{ provider.name }}</dd>
          </div>
          <div>
            <dt class="text-xs text-text-muted">模型领域 / 范围</dt>
            <dd class="mt-0.5 flex items-center gap-1.5">
              <UiBadge :tone="domain === 'image' ? 'info' : 'accent'" size="sm">
                {{ domain === 'image' ? '图片生成' : '聊天模型' }}
              </UiBadge>
              <UiBadge tone="neutral" size="sm">{{ provider.scope === 'global' ? '全局' : '个人' }}</UiBadge>
            </dd>
          </div>
          <div>
            <dt class="text-xs text-text-muted">供应商</dt>
            <dd class="mt-0.5 font-medium text-text">
              {{ provider.provider_name }}
              <code class="ml-1 rounded bg-surface px-1 py-0.5 font-mono text-xs text-text-secondary">
                {{ provider.provider_key }}
              </code>
            </dd>
          </div>
          <div v-if="domain === 'chat' && chatProtocolKey">
            <dt class="text-xs text-text-muted">接入协议</dt>
            <dd class="mt-0.5 font-mono text-xs text-text-secondary">{{ chatProtocolKey }}</dd>
          </div>
          <div>
            <dt class="text-xs text-text-muted">密钥状态</dt>
            <dd class="mt-0.5 font-medium" :class="provider.has_api_key ? 'text-success-strong' : 'text-warning-strong'">
              {{ provider.has_api_key ? `已配置 (${provider.api_key_masked})` : '未配置密钥' }}
            </dd>
          </div>
          <div>
            <dt class="text-xs text-text-muted">启用状态</dt>
            <dd class="mt-0.5">
              <UiBadge :tone="provider.status === 'active' ? 'success' : 'warning'" size="sm">
                {{ provider.status === 'active' ? '已启用' : '已停用' }}
              </UiBadge>
            </dd>
          </div>
          <template v-if="domain === 'chat' && chatProvider">
            <div class="sm:col-span-2">
              <dt class="text-xs text-text-muted">端点地址策略</dt>
              <dd class="mt-0.5 flex flex-wrap items-center gap-2">
                <UiBadge :tone="chatProvider.endpoint_mode === 'fixed' ? 'neutral' : 'info'" size="sm">
                  {{ chatProvider.endpoint_mode === 'fixed' ? '固定地址' : '跟随目录默认' }}
                </UiBadge>
                <span class="break-all font-mono text-xs text-text-secondary">
                  {{ chatProvider.base_url || chatProvider.default_base_url || '使用 SDK 内置默认地址' }}
                </span>
              </dd>
            </div>
          </template>
          <div v-else class="sm:col-span-2">
            <dt class="text-xs text-text-muted">Base URL</dt>
            <dd class="mt-0.5 break-all font-mono text-xs text-text-secondary">
              {{ provider.base_url || '使用供应商默认地址' }}
            </dd>
          </div>
        </dl>
      </template>

      <!-- 编辑模式 -->
      <template v-else>
        <div class="grid gap-4 sm:grid-cols-2">
          <UiFormField label="连接名称" required v-slot="field">
            <UiInput
              :input-id="field.inputId"
              :described-by="field.describedBy"
              v-model="form.name"
              placeholder="输入连接名称"
            />
          </UiFormField>

          <UiFormField label="连接状态" v-slot="field">
            <UiSelect
              :id="field.inputId"
              :aria-describedby="field.describedBy"
              v-model="form.status"
              :options="statusOptions"
            />
          </UiFormField>
        </div>

        <template v-if="domain === 'chat' && chatProvider">
          <div class="rounded-ui-lg border border-border bg-canvas/40 p-4 space-y-3">
            <UiFormField
              label="端点地址策略"
              description="切换模式并保存会同步更新当前凭证的目标源站。"
            >
              <UiRadioGroup
                v-model="form.endpoint_mode"
                orientation="horizontal"
                :options="endpointModeOptions"
              />
            </UiFormField>

            <div v-if="form.endpoint_mode === 'follow_default'" class="rounded-ui-md border border-border-muted bg-surface px-3 py-2 text-xs">
              <div class="text-text-muted">当前目录默认地址</div>
              <div class="mt-0.5 break-all font-mono text-text-secondary">
                {{ chatProvider.default_base_url || '使用 SDK 内置默认地址' }}
              </div>
            </div>

            <UiFormField v-else label="固定 Base URL" required description="将按输入原值透传给协议 SDK" v-slot="field">
              <UiInput
                :input-id="field.inputId"
                :described-by="field.describedBy"
                v-model="form.base_url"
                placeholder="https://api.example.com/v1"
              />
            </UiFormField>
          </div>
        </template>

        <UiFormField v-else label="Base URL（可选）" description="留空表示恢复默认地址" v-slot="field">
          <UiInput
            :input-id="field.inputId"
            :described-by="field.describedBy"
            v-model="form.base_url"
            placeholder="https://api.example.com/v1"
          />
        </UiFormField>

        <div class="rounded-ui-lg border border-border bg-canvas/40 p-4 space-y-3">
          <span class="block text-sm font-semibold text-text-strong">API 密钥变更策略</span>
          <UiRadioGroup
            v-model="keyAction"
            orientation="horizontal"
            :options="keyActionOptions"
          />

          <UiFormField v-if="keyAction === 'replace'" label="新 API Key" v-slot="field">
            <UiInput
              :input-id="field.inputId"
              :described-by="field.describedBy"
              v-model="form.api_key"
              type="password"
              placeholder="输入新的 API Key（留空将清除现有密钥）"
            />
          </UiFormField>

          <UiFormField
            v-if="keyAction === 'reuse'"
            label="选择同范围已有连接"
            description="同厂商连接已置顶推荐。"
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

        <p v-if="validationError" class="text-xs font-medium text-danger-strong">{{ validationError }}</p>
      </template>
    </div>

    <template #footer>
      <template v-if="mode === 'detail'">
        <UiButton variant="ghost" @click="emit('update:open', false)">关闭</UiButton>
        <UiButton v-if="provider?.editable" variant="primary" @click="emit('switchToEdit')">编辑连接</UiButton>
      </template>
      <template v-else>
        <UiButton variant="ghost" :disabled="saving" @click="emit('update:open', false)">取消</UiButton>
        <UiButton variant="primary" :loading="saving" @click="handleSubmit">保存连接</UiButton>
      </template>
    </template>
  </UiDialog>
</template>

<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'

import { UiBadge, UiButton, UiDialog, UiFormField, UiInput, UiRadioGroup, UiSelect } from '@/components/ui'
import type { SelectOption } from '@/components/ui/select'
import type {
  ApiKeyCopySource,
  ChatProviderConfigItem,
  ChatProviderConfigUpdate,
  ImageProviderConfigItem,
  ImageProviderConfigUpdate,
} from '@/api/model-config'
import type { KeyReuseCandidate, ModelDomain } from './model-workspace-types'

const props = defineProps<{
  open: boolean
  mode: 'detail' | 'edit'
  domain: ModelDomain
  provider: ChatProviderConfigItem | ImageProviderConfigItem | null
  getKeyReuseCandidates: (
    domain: ModelDomain,
    providerKey: string | null,
    exclude?: { domain: ModelDomain; id: number },
  ) => KeyReuseCandidate[]
  saving: boolean
}>()

const emit = defineEmits<{
  'update:open': [open: boolean]
  switchToEdit: []
  submit: [payload: { domain: ModelDomain; id: number; body: ChatProviderConfigUpdate | ImageProviderConfigUpdate }]
}>()

const form = reactive({
  name: '',
  status: 'active' as 'active' | 'archived',
  endpoint_mode: 'follow_default' as 'follow_default' | 'fixed',
  base_url: '',
  api_key: '',
})
const keyAction = ref<'keep' | 'replace' | 'reuse'>('keep')
const selectedReuseKey = ref('')
const validationError = ref('')

const endpointModeOptions = [
  { label: '跟随目录默认', value: 'follow_default' },
  { label: '使用固定地址', value: 'fixed' },
]

const statusOptions: SelectOption[] = [
  { label: '启用 (Active)', value: 'active' },
  { label: '停用 (Archived)', value: 'archived' },
]

const dialogTitle = computed(() => {
  if (!props.provider) return '模型连接'
  return props.mode === 'detail' ? `连接详情 · ${props.provider.name}` : `编辑连接 · ${props.provider.name}`
})

const chatProvider = computed<ChatProviderConfigItem | null>(() => (
  props.domain === 'chat' && props.provider ? props.provider as ChatProviderConfigItem : null
))

const chatProtocolKey = computed(() => chatProvider.value?.protocol_key ?? '')

const reuseCandidates = computed(() => {
  if (!props.provider) return []
  return props.getKeyReuseCandidates(props.domain, props.provider.provider_key, {
    domain: props.domain,
    id: props.provider.id,
  })
})

const keyActionOptions = computed(() => [
  { label: '保持现有密钥不变', value: 'keep' },
  { label: '输入新密钥', value: 'replace' },
  {
    label: '复用已有连接密钥',
    value: 'reuse',
    disabled: reuseCandidates.value.length === 0,
  },
])

const reuseSelectOptions = computed<SelectOption[]>(() => (
  reuseCandidates.value.map(item => ({
    label: `${item.recommended ? '[推荐] ' : ''}${item.name}（${item.domain === 'chat' ? '聊天' : '生图'} · ${item.providerName}${item.apiKeyMasked ? ` · ${item.apiKeyMasked}` : ''}）`,
    value: item.key,
  }))
))

watch(
  () => [props.open, props.mode, props.provider] as const,
  ([isOpen]) => {
    if (!isOpen || !props.provider) return
    form.name = props.provider.name
    form.status = props.provider.status === 'archived' ? 'archived' : 'active'
    if (props.domain === 'chat') {
      const currentChat = props.provider as ChatProviderConfigItem
      form.endpoint_mode = currentChat.endpoint_mode === 'fixed' || (!currentChat.endpoint_mode && Boolean(currentChat.base_url))
        ? 'fixed'
        : 'follow_default'
    } else {
      form.endpoint_mode = 'fixed'
    }
    form.base_url = props.provider.base_url ?? ''
    form.api_key = ''
    keyAction.value = 'keep'
    selectedReuseKey.value = reuseCandidates.value[0]?.key ?? ''
    validationError.value = ''
  },
  { immediate: true },
)

function handleSubmit() {
  if (!props.provider) return
  validationError.value = ''
  if (!form.name.trim()) {
    validationError.value = '连接名称不能为空'
    return
  }
  if (props.domain === 'chat' && form.endpoint_mode === 'fixed' && !form.base_url.trim()) {
    validationError.value = '使用固定地址模式时必须填写 Base URL'
    return
  }

  let copySource: ApiKeyCopySource | undefined
  if (keyAction.value === 'reuse') {
    const candidate = reuseCandidates.value.find(item => item.key === selectedReuseKey.value)
    if (!candidate) {
      validationError.value = '请选择需要复用密钥的已有连接'
      return
    }
    copySource = { domain: candidate.domain, provider_config_id: candidate.providerConfigId }
  }

  const body: ChatProviderConfigUpdate | ImageProviderConfigUpdate = props.domain === 'chat'
    ? {
        name: form.name.trim(),
        endpoint_mode: form.endpoint_mode,
        base_url: form.endpoint_mode === 'fixed' ? (form.base_url.trim() || null) : null,
        status: form.status,
        ...(keyAction.value === 'replace' ? { api_key: form.api_key.trim() || '' } : {}),
        ...(copySource ? { copy_api_key_from: copySource } : {}),
      }
    : {
        name: form.name.trim(),
        base_url: form.base_url.trim() || null,
        status: form.status,
        ...(keyAction.value === 'replace' ? { api_key: form.api_key.trim() || '' } : {}),
        ...(copySource ? { copy_api_key_from: copySource } : {}),
      }
  emit('submit', { domain: props.domain, id: props.provider.id, body })
}
</script>
