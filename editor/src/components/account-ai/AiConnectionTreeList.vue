<!-- 文件功能：按供应商连接分组展示模型列表，支持类型/范围搜索筛选与连接/模型快捷操作。 -->
<template>
  <section class="rounded-ui-xl border border-border bg-surface p-5 shadow-xs space-y-4">
    <header class="flex flex-wrap items-center justify-between gap-4 border-b border-border-muted pb-3">
      <div>
        <div class="flex items-center gap-2">
          <h2 class="text-base font-bold text-text-strong">{{ scope === 'global' ? '全局连接与模型' : '连接与模型' }}</h2>
          <UiBadge tone="neutral" size="sm">{{ filteredGroups.length }} 连接 · {{ totalVisibleModels }} 模型</UiBadge>
        </div>
        <p class="mt-0.5 text-xs" :class="catalogSyncState?.last_error ? 'text-warning-strong' : 'text-text-muted'">
          {{ catalogStatusText }}
        </p>
      </div>
      <div class="flex flex-wrap items-center gap-2">
        <UiButton size="sm" @click="emit('addConnection')">
          <Plus class="h-3.5 w-3.5" />
          <span>添加连接</span>
        </UiButton>
      </div>
    </header>

    <div
      class="grid gap-3"
      :class="scope === 'personal' ? 'sm:grid-cols-[minmax(220px,1fr)_160px_150px]' : 'sm:grid-cols-[minmax(220px,1fr)_160px]'"
    >
      <SimpleSearchBar v-model="keyword" placeholder="搜索连接名、供应商、模型名称或 ID" />
      <UiSelect v-model="domainFilter" :options="domainOptions" />
      <UiSelect v-if="scope === 'personal'" v-model="scopeFilter" :options="scopeOptions" />
    </div>

    <div v-if="loading" class="py-10 text-center text-sm text-text-muted">
      正在加载模型连接配置…
    </div>
    <div v-else-if="filteredGroups.length === 0" class="rounded-ui-lg border border-dashed border-border py-10 text-center text-sm text-text-muted">
      {{ groups.length === 0 ? '暂无模型连接，点击右上角「添加连接」开始配置。' : '没有匹配的连接或模型，请调整搜索条件。' }}
    </div>

    <div v-else class="space-y-4">
      <article
        v-for="group in filteredGroups"
        :key="group.key"
        class="overflow-hidden rounded-ui-lg border border-border bg-surface"
      >
        <!-- 连接头部 -->
        <div class="flex flex-wrap items-start justify-between gap-3 border-b border-border-muted bg-canvas/60 px-4 py-3">
          <div class="min-w-0 flex-1 space-y-1">
            <div class="flex flex-wrap items-center gap-2">
              <h3 class="truncate text-sm font-bold text-text-strong" :title="group.provider.name">
                {{ group.provider.name }}
              </h3>
              <UiBadge :tone="group.domain === 'image' ? 'info' : 'accent'" size="sm">
                {{ group.domain === 'image' ? '图片生成' : '聊天模型' }}
              </UiBadge>
              <UiBadge tone="neutral" size="sm">
                {{ group.provider.scope === 'global' ? '全局' : '个人' }}
              </UiBadge>
              <UiBadge :tone="group.provider.status === 'active' ? 'success' : 'warning'" size="sm">
                {{ group.provider.status === 'active' ? '已启用' : '已停用' }}
              </UiBadge>
              <span
                class="inline-flex items-center gap-1 text-xs font-medium"
                :class="group.provider.has_api_key ? 'text-success-strong' : 'text-warning-strong'"
              >
                <span
                  class="inline-block h-1.5 w-1.5 rounded-full"
                  :class="group.provider.has_api_key ? 'bg-success' : 'bg-warning'"
                />
                {{ group.provider.has_api_key ? `密钥已配置 (${group.provider.api_key_masked})` : '未配置密钥' }}
              </span>
            </div>

            <div class="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-text-muted">
              <span class="font-medium text-text-secondary">{{ group.provider.provider_name }}</span>
              <span class="inline-flex items-center gap-1">
                <code class="rounded border border-border-muted bg-surface px-1.5 py-0.5 font-mono text-[11px] text-text-secondary">
                  {{ group.provider.provider_key }}
                </code>
                <UiIconButton
                  size="xs"
                  variant="ghost"
                  :label="copiedText === group.provider.provider_key ? '已复制' : '复制供应商 Key'"
                  @click="copyText(group.provider.provider_key)"
                >
                  <Check v-if="copiedText === group.provider.provider_key" class="h-3 w-3 text-success-strong" />
                  <Copy v-else class="h-3 w-3" />
                </UiIconButton>
              </span>
              <template v-if="group.domain === 'chat'">
                <UiBadge
                  :tone="isFixedChatEndpoint(asChatProvider(group.provider)) ? 'neutral' : 'info'"
                  size="sm"
                >
                  {{ isFixedChatEndpoint(asChatProvider(group.provider)) ? '固定地址' : '跟随默认' }}
                </UiBadge>
                <span
                  v-if="isFixedChatEndpoint(asChatProvider(group.provider))"
                  class="truncate font-mono text-[11px]"
                  :title="asChatProvider(group.provider).base_url || ''"
                >
                  {{ asChatProvider(group.provider).base_url }}
                </span>
                <span
                  v-else-if="asChatProvider(group.provider).default_base_url"
                  class="truncate font-mono text-[11px]"
                  :title="`默认地址：${asChatProvider(group.provider).default_base_url}`"
                >
                  {{ asChatProvider(group.provider).default_base_url }}
                </span>
              </template>
              <span v-else-if="group.provider.base_url" class="truncate font-mono text-[11px]" :title="group.provider.base_url">
                {{ group.provider.base_url }}
              </span>
              <span v-if="group.provider.updated_at">
                更新于 {{ formatDateTime(group.provider.updated_at) }}
              </span>
            </div>
          </div>

          <div class="flex shrink-0 items-center gap-1.5">
            <UiButton
              v-if="group.provider.editable && group.provider.status === 'active'"
              variant="secondary"
              size="sm"
              @click="emit('addModelForProvider', group.domain, group.provider)"
            >
              <Plus class="h-3.5 w-3.5" />
              <span>添加模型</span>
            </UiButton>
            <UiButton variant="ghost" size="sm" @click="emit('viewProvider', group.domain, group.provider)">
              查看
            </UiButton>
            <UiButton
              v-if="group.provider.editable"
              variant="ghost"
              size="sm"
              @click="emit('editProvider', group.domain, group.provider)"
            >
              编辑
            </UiButton>
            <UiButton
              v-if="group.provider.editable"
              variant="ghost"
              size="sm"
              class="text-danger hover:bg-danger-muted hover:text-danger-strong"
              @click="emit('deleteProvider', group.domain, group.provider)"
            >
              删除
            </UiButton>
          </div>
        </div>

        <!-- 连接下属模型列表 -->
        <div v-if="group.models.length === 0" class="flex items-center gap-1.5 px-4 py-4 text-xs text-text-muted">
          <span>该连接下还没有已启用模型。</span>
          <UiButton
            v-if="group.provider.editable && group.provider.status === 'active'"
            variant="ghost"
            size="sm"
            class="h-auto px-1.5 py-0.5 text-xs font-semibold text-accent"
            @click="emit('addModelForProvider', group.domain, group.provider)"
          >
            立即添加模型
          </UiButton>
        </div>

        <div v-else class="overflow-x-auto">
          <table class="w-full min-w-[780px] table-fixed text-left text-sm">
            <thead class="border-b border-border-muted bg-surface-muted/40 text-xs font-semibold text-text-muted">
              <tr>
                <th class="w-56 px-4 py-2 whitespace-nowrap">模型名称</th>
                <th class="w-56 px-4 py-2 whitespace-nowrap">模型 ID</th>
                <th class="px-4 py-2 whitespace-nowrap">能力特征</th>
                <th class="w-44 px-4 py-2 text-right whitespace-nowrap">操作</th>
              </tr>
            </thead>
            <tbody class="divide-y divide-border-muted">
              <tr
                v-for="model in group.models"
                :key="`${group.domain}:${model.id}`"
                class="cursor-pointer bg-surface transition hover:bg-surface-hover"
                @click="handleModelRowClick(group.domain, model)"
              >
                <td class="px-4 py-2.5">
                  <div class="flex items-center gap-1.5 min-w-0">
                    <span
                      class="inline-block h-1.5 w-1.5 shrink-0 rounded-full"
                      :class="model.status === 'active' ? 'bg-success' : 'bg-text-disabled'"
                    />
                    <span class="truncate font-semibold text-text-strong" :title="model.name">{{ model.name }}</span>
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
                </td>
                <td class="px-4 py-2.5">
                  <div class="inline-flex max-w-full items-center gap-1">
                    <code
                      class="truncate rounded border border-border-muted bg-canvas px-1.5 py-0.5 font-mono text-xs text-text-secondary"
                      :title="model.model_id"
                    >
                      {{ model.model_id }}
                    </code>
                    <UiIconButton
                      size="xs"
                      variant="ghost"
                      :label="copiedText === model.model_id ? '已复制' : '复制模型 ID'"
                      @click.stop="copyText(model.model_id)"
                    >
                      <Check v-if="copiedText === model.model_id" class="h-3 w-3 text-success-strong" />
                      <Copy v-else class="h-3 w-3" />
                    </UiIconButton>
                  </div>
                </td>
                <td class="px-4 py-2.5">
                  <div class="flex flex-wrap items-center gap-1">
                    <template v-if="group.domain === 'chat'">
                      <UiBadge
                        v-for="badge in getChatCapabilityBadges(model as ChatModelConfigItem)"
                        :key="badge.label"
                        :tone="badge.tone"
                        size="sm"
                      >
                        {{ badge.label }}
                      </UiBadge>
                    </template>
                    <template v-else>
                      <UiBadge tone="info" size="sm">图片生成</UiBadge>
                      <UiBadge v-if="(model as ImageModelConfigItem).capability?.supports_mask" tone="success" size="sm">
                        支持蒙版
                      </UiBadge>
                    </template>
                  </div>
                </td>
                <td class="px-4 py-2.5 text-right whitespace-nowrap" @click.stop>
                  <div class="flex items-center justify-end gap-1">
                    <UiButton variant="ghost" size="sm" @click="emit('viewModel', group.domain, model)">查看</UiButton>
                    <UiButton
                      v-if="model.editable"
                      variant="ghost"
                      size="sm"
                      @click="emit('editModel', group.domain, model)"
                    >
                      编辑
                    </UiButton>
                    <UiButton
                      v-if="model.editable"
                      variant="ghost"
                      size="sm"
                      class="text-danger hover:bg-danger-muted hover:text-danger-strong"
                      @click="emit('deleteModel', group.domain, model)"
                    >
                      删除
                    </UiButton>
                  </div>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </article>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import { Check, Copy, Plus } from '@lucide/vue'

import SimpleSearchBar from '@/components/patterns/SimpleSearchBar.vue'
import { UiBadge, UiButton, UiIconButton, UiSelect } from '@/components/ui'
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
import { formatDateTime } from '@/utils/format'
import {
  getChatCapabilityBadges,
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
const copiedText = ref<string | null>(null)
let copyTimer: ReturnType<typeof setTimeout> | null = null

const domainOptions = [
  { label: '全部类型', value: 'all' },
  { label: '聊天模型', value: 'chat' },
  { label: '图片生成', value: 'image' },
]

const scopeOptions = [
  { label: '全部范围', value: 'all' },
  { label: '个人配置', value: 'personal' },
  { label: '全局共享', value: 'global' },
]

const catalogStatusText = computed(() => {
  const state = props.catalogSyncState
  if (!state) return 'Models.dev 规格目录驱动能力与预算'
  if (state.last_error) return `目录版本 ${state.catalog_version ?? '未初始化'}（上次同步异常：${state.last_error}）`
  return state.last_success_at
    ? `目录版本 ${state.catalog_version ?? '—'} · 已同步`
    : `当前使用启动目录 ${state.catalog_version ?? '—'}（管理员可点击刷新目录同步全量模型）`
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

function handleModelRowClick(domain: ModelDomain, model: ChatModelConfigItem | ImageModelConfigItem) {
  if (model.editable) {
    emit('editModel', domain, model)
  } else {
    emit('viewModel', domain, model)
  }
}

async function copyText(value: string) {
  try {
    await navigator.clipboard.writeText(value)
    copiedText.value = value
    if (copyTimer) clearTimeout(copyTimer)
    copyTimer = setTimeout(() => {
      copiedText.value = null
    }, 1500)
  } catch {
    // 剪贴板不可用时静默忽略
  }
}
</script>
