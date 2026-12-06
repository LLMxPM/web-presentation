<!-- 文件功能：按供应商连接分组展示精简的模型列表，支持快速搜索、分段筛选与紧凑的连接/模型操作。 -->
<template>
  <section class="rounded-ui-xl border border-border bg-surface p-5 shadow-xs space-y-4">
    <header class="flex flex-wrap items-center justify-between gap-3 border-b border-border-muted pb-3">
      <div class="min-w-0 flex-1">
        <div class="flex items-center gap-2">
          <h2 class="text-base font-bold text-text-strong">{{ scope === 'global' ? '全局连接与模型' : '连接与模型' }}</h2>
          <span class="text-xs font-medium text-text-muted">{{ filteredGroups.length }} 连接 · {{ totalVisibleModels }} 模型</span>
        </div>
        <p v-if="catalogSyncState?.last_error" class="mt-0.5 text-xs text-warning-strong">
          目录同步异常：{{ catalogSyncState.last_error }}
        </p>
      </div>
      <div class="flex shrink-0 items-center gap-2">
        <UiButton size="sm" @click="emit('addConnection')">
          <Plus class="h-3.5 w-3.5" />
          <span>添加连接</span>
        </UiButton>
      </div>
    </header>

    <div class="flex flex-wrap items-center gap-2">
      <SimpleSearchBar v-model="keyword" class="min-w-[200px] flex-1" placeholder="搜索连接或模型" />
      <UiSegmentedControl v-model="domainFilter" class="w-[168px] shrink-0" :options="domainOptions" />
      <UiSegmentedControl
        v-if="showScopeFilter"
        v-model="scopeFilter"
        class="w-[168px] shrink-0"
        :options="scopeOptions"
      />
    </div>

    <div v-if="loading" class="py-10 text-center text-sm text-text-muted">
      正在加载模型连接配置…
    </div>
    <div v-else-if="filteredGroups.length === 0" class="rounded-ui-lg border border-dashed border-border py-10 text-center text-sm text-text-muted">
      {{ groups.length === 0 ? '暂无模型连接，点击右上角「添加连接」开始配置。' : '没有匹配的连接或模型，请调整搜索条件。' }}
    </div>

    <div v-else class="space-y-3">
      <article
        v-for="group in filteredGroups"
        :key="group.key"
        class="overflow-hidden rounded-ui-lg border border-border bg-surface"
      >
        <!-- 连接头部 -->
        <div class="flex flex-wrap items-start justify-between gap-3 border-b border-border-muted bg-canvas/50 px-4 py-3">
          <div class="min-w-0 flex-1 space-y-1">
            <div class="flex min-w-0 flex-wrap items-center gap-1.5">
              <h3 class="truncate text-sm font-semibold text-text-strong" :title="group.provider.name">
                {{ group.provider.name }}
              </h3>
              <UiBadge :tone="group.domain === 'image' ? 'info' : 'neutral'" size="sm">
                {{ group.domain === 'image' ? '生图' : '聊天' }}
              </UiBadge>
              <UiBadge v-if="scope === 'personal' && group.provider.scope === 'global'" tone="neutral" size="sm">
                全局
              </UiBadge>
              <UiBadge v-if="group.provider.status !== 'active'" tone="warning" size="sm">
                已停用
              </UiBadge>
              <UiBadge v-if="!group.provider.has_api_key" tone="warning" size="sm">
                未配置密钥
              </UiBadge>
              <UiBadge
                v-if="group.domain === 'chat' && isFixedChatEndpoint(asChatProvider(group.provider))"
                tone="neutral"
                size="sm"
              >
                自定义地址
              </UiBadge>
            </div>

            <div
              v-if="getProviderMetaParts(group).length > 0"
              class="flex flex-wrap items-center gap-x-2 gap-y-0.5 text-xs text-text-muted"
            >
              <template v-for="(part, idx) in getProviderMetaParts(group)" :key="part.key">
                <span v-if="idx > 0" aria-hidden="true" class="text-text-faint">·</span>
                <span
                  :class="part.mono ? 'max-w-[320px] truncate font-mono text-[11px]' : undefined"
                  :title="part.title"
                >
                  {{ part.text }}
                </span>
              </template>
            </div>
          </div>

          <div class="flex shrink-0 items-center gap-1">
            <template v-if="group.provider.editable">
              <UiButton
                v-if="group.provider.status === 'active'"
                variant="secondary"
                size="sm"
                @click="emit('addModelForProvider', group.domain, group.provider)"
              >
                <Plus class="h-3.5 w-3.5" />
                <span>添加模型</span>
              </UiButton>
              <UiButton variant="ghost" size="sm" @click="emit('editProvider', group.domain, group.provider)">
                编辑
              </UiButton>
              <UiDropdownMenu
                :items="providerMoreItems"
                @select="handleProviderMenuSelect($event, group.domain, group.provider)"
              >
                <template #trigger>
                  <UiIconButton size="sm" variant="ghost" label="更多连接操作">
                    <MoreHorizontal class="h-4 w-4" />
                  </UiIconButton>
                </template>
              </UiDropdownMenu>
            </template>
            <UiButton
              v-else
              variant="ghost"
              size="sm"
              @click="emit('viewProvider', group.domain, group.provider)"
            >
              查看
            </UiButton>
          </div>
        </div>

        <!-- 连接下属模型列表 -->
        <div v-if="group.models.length === 0" class="flex items-center gap-2 px-4 py-3 text-xs text-text-muted">
          <span>该连接下还没有模型。</span>
          <UiButton
            v-if="group.provider.editable && group.provider.status === 'active'"
            variant="ghost"
            size="sm"
            @click="emit('addModelForProvider', group.domain, group.provider)"
          >
            立即添加模型
          </UiButton>
        </div>

        <ul v-else class="divide-y divide-border-muted">
          <li
            v-for="model in group.models"
            :key="`${group.domain}:${model.id}`"
            class="flex cursor-pointer items-center justify-between gap-4 px-4 py-2.5 transition-colors hover:bg-surface-hover"
            @click="handleModelRowClick(group.domain, model)"
          >
            <div class="min-w-0 flex-1 space-y-0.5">
              <div class="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1">
                <span
                  class="inline-block h-1.5 w-1.5 shrink-0 rounded-full"
                  :class="model.status === 'active' ? 'bg-success' : 'bg-text-disabled'"
                  :title="model.status === 'active' ? '已启用' : '已停用'"
                />
                <span class="truncate text-sm font-medium text-text-strong" :title="model.name">
                  {{ model.name }}
                </span>
                <code class="truncate font-mono text-xs text-text-muted" :title="model.model_id">
                  {{ model.model_id }}
                </code>
                <UiBadge v-if="model.status !== 'active'" tone="warning" size="sm">
                  已停用
                </UiBadge>
                <UiBadge
                  v-for="slotLabel in getBoundSlotLabels(group.domain, model.id)"
                  :key="slotLabel"
                  tone="success"
                  size="sm"
                  class="shrink-0"
                >
                  {{ slotLabel }}
                </UiBadge>
              </div>
              <p
                v-if="getModelCapabilitySummary(group.domain, model)"
                class="truncate pl-3.5 text-xs text-text-muted"
              >
                {{ getModelCapabilitySummary(group.domain, model) }}
              </p>
            </div>

            <div class="flex shrink-0 items-center gap-1" @click.stop>
              <template v-if="model.editable">
                <UiButton variant="ghost" size="sm" @click="emit('editModel', group.domain, model)">
                  编辑
                </UiButton>
                <UiDropdownMenu
                  :items="modelMoreItems"
                  @select="handleModelMenuSelect($event, group.domain, model)"
                >
                  <template #trigger>
                    <UiIconButton size="sm" variant="ghost" label="更多模型操作">
                      <MoreHorizontal class="h-4 w-4" />
                    </UiIconButton>
                  </template>
                </UiDropdownMenu>
              </template>
              <UiButton
                v-else
                variant="ghost"
                size="sm"
                @click="emit('viewModel', group.domain, model)"
              >
                查看
              </UiButton>
            </div>
          </li>
        </ul>
      </article>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import { Copy, Eye, MoreHorizontal, Plus, Trash2 } from '@lucide/vue'

import SimpleSearchBar from '@/components/patterns/SimpleSearchBar.vue'
import {
  UiBadge,
  UiButton,
  UiDropdownMenu,
  UiIconButton,
  UiSegmentedControl,
  type DropdownMenuEntry,
} from '@/components/ui'
import type {
  AiLlmConfigScope,
  ChatBindingItem,
  ChatModelConfigItem,
  ChatProviderConfigItem,
  ImageBindingItem,
  ImageModelConfigItem,
  ImageProviderConfigItem,
  ModelCatalogSyncItem,
} from '@/api/model-config'
import { Message } from '@/utils/message'
import {
  getChatCapabilityLabels,
  getImageCapabilityLabels,
  type ConnectionGroup,
  type DomainFilter,
  type ModelDomain,
  type ScopeFilter,
} from './model-workspace-types'

const props = defineProps<{
  scope: AiLlmConfigScope
  groups: ConnectionGroup[]
  catalogSyncState: ModelCatalogSyncItem | null
  slotBindings: {
    agent_coordinator: ChatBindingItem
    image_understanding: ChatBindingItem
    image_generation: ImageBindingItem
  } | null
  loading: boolean
}>()

const emit = defineEmits<{
  addConnection: []
  addModelForProvider: [domain: ModelDomain, provider: ChatProviderConfigItem | ImageProviderConfigItem]
  viewProvider: [domain: ModelDomain, provider: ChatProviderConfigItem | ImageProviderConfigItem]
  editProvider: [domain: ModelDomain, provider: ChatProviderConfigItem | ImageProviderConfigItem]
  deleteProvider: [domain: ModelDomain, provider: ChatProviderConfigItem | ImageProviderConfigItem]
  viewModel: [domain: ModelDomain, model: ChatModelConfigItem | ImageModelConfigItem]
  editModel: [domain: ModelDomain, model: ChatModelConfigItem | ImageModelConfigItem]
  deleteModel: [domain: ModelDomain, model: ChatModelConfigItem | ImageModelConfigItem]
}>()

const keyword = ref('')
const domainFilter = ref<DomainFilter>('all')
const scopeFilter = ref<ScopeFilter>('all')

const domainOptions = [
  { label: '全部', value: 'all' },
  { label: '聊天', value: 'chat' },
  { label: '生图', value: 'image' },
]

const scopeOptions = [
  { label: '全部', value: 'all' },
  { label: '个人', value: 'personal' },
  { label: '全局', value: 'global' },
]

const providerMoreItems: DropdownMenuEntry[] = [
  { label: '查看详情', value: 'view', icon: Eye },
  { separator: true },
  { label: '删除连接', value: 'delete', icon: Trash2, danger: true },
]

const modelMoreItems: DropdownMenuEntry[] = [
  { label: '查看详情', value: 'view', icon: Eye },
  { label: '复制模型 ID', value: 'copy', icon: Copy },
  { separator: true },
  { label: '删除模型', value: 'delete', icon: Trash2, danger: true },
]

/** 仅在个人作用域且存在全局共享连接（或已选中作用域过滤）时展示范围切换。 */
const showScopeFilter = computed(() => {
  if (props.scope !== 'personal') return false
  return scopeFilter.value !== 'all' || props.groups.some(group => group.provider.scope === 'global')
})

const filteredGroups = computed<ConnectionGroup[]>(() => {
  const query = keyword.value.trim().toLowerCase()
  const result: ConnectionGroup[] = []
  for (const group of props.groups) {
    if (domainFilter.value !== 'all' && group.domain !== domainFilter.value) continue
    if (props.scope === 'personal' && scopeFilter.value !== 'all' && group.provider.scope !== scopeFilter.value) continue
    if (!query) {
      result.push(group)
      continue
    }
    const providerHit = [
      group.provider.name,
      group.provider.provider_key,
      group.provider.provider_name,
      group.provider.base_url ?? '',
    ].some(field => field.toLowerCase().includes(query))
    const matchedModels = group.models.filter(model =>
      [model.name, model.model_id].some(field => field.toLowerCase().includes(query)),
    )
    if (providerHit) {
      result.push(group)
    } else if (matchedModels.length > 0) {
      result.push({ ...group, models: matchedModels } as ConnectionGroup)
    }
  }
  return result
})

const totalVisibleModels = computed(() => filteredGroups.value.reduce((acc, g) => acc + g.models.length, 0))

/** 将通用供应商连接项断言为聊天供应商配置，用于读取端点模式字段。 */
function asChatProvider(provider: ChatProviderConfigItem | ImageProviderConfigItem): ChatProviderConfigItem {
  return provider as ChatProviderConfigItem
}

/** 判断聊天连接当前是否采用固定地址模式。 */
function isFixedChatEndpoint(provider: ChatProviderConfigItem): boolean {
  return provider.endpoint_mode === 'fixed' || Boolean(provider.base_url)
}

/** 生成连接头部的精简元信息片段（去重供应商名、脱敏密钥、接口地址）。 */
function getProviderMetaParts(group: ConnectionGroup): Array<{ key: string; text: string; mono?: boolean; title?: string }> {
  const parts: Array<{ key: string; text: string; mono?: boolean; title?: string }> = []
  const providerName = group.provider.provider_name?.trim()
  if (providerName && providerName.toLowerCase() !== group.provider.name.trim().toLowerCase()) {
    parts.push({ key: 'provider', text: providerName })
  }
  if (group.provider.has_api_key) {
    parts.push({
      key: 'key',
      text: `密钥 ${group.provider.api_key_masked || '已配置'}`,
    })
  }
  const endpointUrl = group.domain === 'chat'
    ? (isFixedChatEndpoint(asChatProvider(group.provider))
      ? asChatProvider(group.provider).base_url
      : asChatProvider(group.provider).default_base_url)
    : group.provider.base_url
  if (endpointUrl) {
    parts.push({
      key: 'url',
      text: endpointUrl,
      mono: true,
      title: endpointUrl,
    })
  }
  return parts
}

/** 返回当前模型绑定的默认能力用途标签列表。 */
function getBoundSlotLabels(domain: ModelDomain, modelId: number): string[] {
  if (!props.slotBindings) return []
  const labels: string[] = []
  if (domain === 'chat') {
    if (props.slotBindings.agent_coordinator?.model_config_id === modelId) labels.push('默认助手')
    if (props.slotBindings.image_understanding?.model_config_id === modelId) labels.push('默认识图')
  } else if (props.slotBindings.image_generation?.model_config_id === modelId) {
    labels.push('默认生图')
  }
  return labels
}

/** 返回模型行副标题展示的纯文本能力摘要。 */
function getModelCapabilitySummary(domain: ModelDomain, model: ChatModelConfigItem | ImageModelConfigItem): string {
  const labels = domain === 'chat'
    ? getChatCapabilityLabels(model as ChatModelConfigItem)
    : getImageCapabilityLabels(model as ImageModelConfigItem)
  return labels.join(' · ')
}

/** 点击模型行时，可编辑模型进入编辑弹窗，只读模型进入详情弹窗。 */
function handleModelRowClick(domain: ModelDomain, model: ChatModelConfigItem | ImageModelConfigItem) {
  if (model.editable) {
    emit('editModel', domain, model)
  } else {
    emit('viewModel', domain, model)
  }
}

/** 处理连接更多操作菜单选择事件。 */
function handleProviderMenuSelect(
  action: string,
  domain: ModelDomain,
  provider: ChatProviderConfigItem | ImageProviderConfigItem,
) {
  if (action === 'view') {
    emit('viewProvider', domain, provider)
  } else if (action === 'delete') {
    emit('deleteProvider', domain, provider)
  }
}

/** 处理模型更多操作菜单选择事件。 */
function handleModelMenuSelect(
  action: string,
  domain: ModelDomain,
  model: ChatModelConfigItem | ImageModelConfigItem,
) {
  if (action === 'view') {
    emit('viewModel', domain, model)
  } else if (action === 'copy') {
    void copyText(model.model_id)
  } else if (action === 'delete') {
    emit('deleteModel', domain, model)
  }
}

/** 复制指定文本到剪贴板并提示结果。 */
async function copyText(value: string) {
  try {
    await navigator.clipboard.writeText(value)
    Message.success('已复制模型 ID')
  } catch {
    // 剪贴板不可用时静默忽略
  }
}
</script>
