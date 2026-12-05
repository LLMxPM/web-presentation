/**
 * 文件功能：统一管理个人/全局模型工作台的目录加载、连接/模型 CRUD、同范围密钥复用与槽位保存逻辑。
 */
import { computed, toValue, type MaybeRefOrGetter } from 'vue'
import { useQuery, useQueryClient } from '@tanstack/vue-query'

import {
  createChatModelConfig,
  createChatProviderConfig,
  createImageModelConfig,
  createImageProviderConfig,
  deleteChatModelConfig,
  deleteChatProviderConfig,
  deleteImageModelConfig,
  deleteImageProviderConfig,
  getChatModelBinding,
  getImageModelBinding,
  getModelCatalogSyncState,
  listChatModelCatalog,
  listChatModelConfigs,
  listChatProviderCatalog,
  listChatProviderConfigs,
  listImageModelConfigs,
  listImageProviderCatalog,
  listImageProviderConfigs,
  refreshModelCatalog,
  updateChatModelBinding,
  updateChatModelConfig,
  updateChatProviderConfig,
  updateImageModelBinding,
  updateImageModelConfig,
  updateImageProviderConfig,
  type AiLlmConfigScope,
  type ApiKeyCopySource,
  type ChatModelConfigCreate,
  type ChatModelConfigItem,
  type ChatModelConfigUpdate,
  type ChatProviderConfigCreate,
  type ChatProviderConfigItem,
  type ChatProviderConfigUpdate,
  type ImageModelConfigCreate,
  type ImageModelConfigItem,
  type ImageModelConfigUpdate,
  type ImageProviderConfigCreate,
  type ImageProviderConfigItem,
  type ImageProviderConfigUpdate,
} from '@/api/model-config'
import {
  isRecommendedKeyPair,
  type ConnectionGroup,
  type KeyReuseCandidate,
  type ModelDomain,
  type ModelSlotKey,
} from './model-workspace-types'

export interface WizardCreateConnectionInput {
  domain: ModelDomain
  name: string
  providerKey: string
  endpointMode: 'follow_default' | 'fixed'
  baseUrl: string
  apiKey: string
  copyFrom: ApiKeyCopySource | null
  selectedModels: Array<{ modelId: string; name: string }>
  bindSlots: ModelSlotKey[]
}

/** 为指定 scope（personal 或 global）提供模型工作台全部数据与操作。 */
export function useModelWorkspace(scopeSource: MaybeRefOrGetter<AiLlmConfigScope>) {
  const queryClient = useQueryClient()
  const scope = computed(() => toValue(scopeSource))
  const explicitBindingScope = computed<AiLlmConfigScope | undefined>(() =>
    scope.value === 'global' ? 'global' : undefined,
  )

  const chatProviderCatalogQuery = useQuery({
    queryKey: ['ai-chat-provider-catalog'],
    queryFn: () => listChatProviderCatalog(),
  })
  const imageProviderCatalogQuery = useQuery({
    queryKey: ['ai-image-provider-catalog'],
    queryFn: () => listImageProviderCatalog(),
  })
  const catalogSyncStateQuery = useQuery({
    queryKey: ['ai-model-catalog-sync'],
    queryFn: () => getModelCatalogSyncState(),
  })
  const chatProvidersQuery = useQuery({
    queryKey: ['ai-chat-provider-configs'],
    queryFn: () => listChatProviderConfigs(),
  })
  const imageProvidersQuery = useQuery({
    queryKey: ['ai-image-provider-configs'],
    queryFn: () => listImageProviderConfigs(),
  })
  const chatModelsQuery = useQuery({
    queryKey: ['ai-chat-model-configs'],
    queryFn: () => listChatModelConfigs(),
  })
  const imageModelsQuery = useQuery({
    queryKey: ['ai-image-model-configs'],
    queryFn: () => listImageModelConfigs(),
  })
  const slotBindingsQuery = useQuery({
    queryKey: computed(() => ['ai-slot-bindings', scope.value]),
    queryFn: async () => {
      const targetScope = explicitBindingScope.value
      const [coordinator, vision, image] = await Promise.all([
        getChatModelBinding('agent_coordinator', targetScope),
        getChatModelBinding('image_understanding', targetScope),
        getImageModelBinding(targetScope),
      ])
      return {
        agent_coordinator: coordinator,
        image_understanding: vision,
        image_generation: image,
      }
    },
  })

  const chatCatalogProviders = computed(() => chatProviderCatalogQuery.data.value ?? [])
  const imageCatalogProviders = computed(() => imageProviderCatalogQuery.data.value ?? [])
  const catalogSyncState = computed(() => catalogSyncStateQuery.data.value ?? null)

  const chatProviders = computed<ChatProviderConfigItem[]>(() => {
    const all = chatProvidersQuery.data.value ?? []
    return scope.value === 'global' ? all.filter(item => item.scope === 'global') : all
  })
  const imageProviders = computed<ImageProviderConfigItem[]>(() => {
    const all = imageProvidersQuery.data.value ?? []
    return scope.value === 'global' ? all.filter(item => item.scope === 'global') : all
  })
  const chatModels = computed<ChatModelConfigItem[]>(() => {
    const all = chatModelsQuery.data.value ?? []
    return scope.value === 'global' ? all.filter(item => item.scope === 'global') : all
  })
  const imageModels = computed<ImageModelConfigItem[]>(() => {
    const all = imageModelsQuery.data.value ?? []
    return scope.value === 'global' ? all.filter(item => item.scope === 'global') : all
  })

  const slotBindings = computed(() => slotBindingsQuery.data.value ?? null)

  const connectionGroups = computed<ConnectionGroup[]>(() => {
    const chatByProvider = new Map<number, ChatModelConfigItem[]>()
    for (const model of chatModels.value) {
      const list = chatByProvider.get(model.provider_config_id) ?? []
      list.push(model)
      chatByProvider.set(model.provider_config_id, list)
    }
    const imageByProvider = new Map<number, ImageModelConfigItem[]>()
    for (const model of imageModels.value) {
      const list = imageByProvider.get(model.provider_config_id) ?? []
      list.push(model)
      imageByProvider.set(model.provider_config_id, list)
    }

    const groups: ConnectionGroup[] = [
      ...chatProviders.value.map(provider => ({
        key: `chat:${provider.id}`,
        domain: 'chat' as const,
        provider,
        models: chatByProvider.get(provider.id) ?? [],
      })),
      ...imageProviders.value.map(provider => ({
        key: `image:${provider.id}`,
        domain: 'image' as const,
        provider,
        models: imageByProvider.get(provider.id) ?? [],
      })),
    ]
    return groups.sort((a, b) => {
      if (a.provider.scope !== b.provider.scope) return a.provider.scope === 'personal' ? -1 : 1
      return (b.provider.updated_at ?? '').localeCompare(a.provider.updated_at ?? '')
    })
  })

  const isLoading = computed(() => (
    chatProvidersQuery.isLoading.value
    || imageProvidersQuery.isLoading.value
    || chatModelsQuery.isLoading.value
    || imageModelsQuery.isLoading.value
    || slotBindingsQuery.isLoading.value
  ))

  const hasError = computed(() => Boolean(
    chatProvidersQuery.error.value
    || imageProvidersQuery.error.value
    || chatModelsQuery.error.value
    || imageModelsQuery.error.value
    || slotBindingsQuery.error.value
  ))

  /** 列出同范围且当前用户可编辑、已配置密钥的连接作为 Key 复用候选，同厂商置顶。 */
  function getKeyReuseCandidates(
    targetDomain: ModelDomain,
    targetProviderKey: string | null,
    exclude?: { domain: ModelDomain; id: number },
  ): KeyReuseCandidate[] {
    const candidates: KeyReuseCandidate[] = []
    for (const provider of chatProviders.value) {
      if (provider.scope !== scope.value || !provider.editable || !provider.has_api_key) continue
      if (exclude?.domain === 'chat' && exclude.id === provider.id) continue
      candidates.push({
        key: `chat:${provider.id}`,
        domain: 'chat',
        providerConfigId: provider.id,
        name: provider.name,
        providerKey: provider.provider_key,
        providerName: provider.provider_name,
        apiKeyMasked: provider.api_key_masked ?? null,
        recommended: isRecommendedKeyPair('chat', provider.provider_key, targetDomain, targetProviderKey),
      })
    }
    for (const provider of imageProviders.value) {
      if (provider.scope !== scope.value || !provider.editable || !provider.has_api_key) continue
      if (exclude?.domain === 'image' && exclude.id === provider.id) continue
      candidates.push({
        key: `image:${provider.id}`,
        domain: 'image',
        providerConfigId: provider.id,
        name: provider.name,
        providerKey: provider.provider_key,
        providerName: provider.provider_name,
        apiKeyMasked: provider.api_key_masked ?? null,
        recommended: isRecommendedKeyPair('image', provider.provider_key, targetDomain, targetProviderKey),
      })
    }
    return candidates.sort((a, b) => Number(b.recommended) - Number(a.recommended))
  }

  /** 拉取指定聊天供应商的 Models.dev 模型目录。 */
  async function fetchChatCatalogModels(providerKey: string, query?: string) {
    return listChatModelCatalog(providerKey, query)
  }

  /** 刷新工作台全部相关查询缓存。 */
  async function invalidateAll() {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: ['ai-chat-provider-configs'] }),
      queryClient.invalidateQueries({ queryKey: ['ai-image-provider-configs'] }),
      queryClient.invalidateQueries({ queryKey: ['ai-chat-model-configs'] }),
      queryClient.invalidateQueries({ queryKey: ['ai-image-model-configs'] }),
      queryClient.invalidateQueries({ queryKey: ['ai-slot-bindings'] }),
      queryClient.invalidateQueries({ queryKey: ['agents'] }),
    ])
  }

  /** 刷新服务端 Models.dev 目录缓存并重拉前端目录。 */
  async function syncCatalog() {
    await refreshModelCatalog()
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: ['ai-chat-provider-catalog'] }),
      queryClient.invalidateQueries({ queryKey: ['ai-model-catalog-sync'] }),
      queryClient.invalidateQueries({ queryKey: ['ai-chat-model-configs'] }),
      queryClient.invalidateQueries({ queryKey: ['ai-slot-bindings'] }),
    ])
  }

  /** 保存单个能力用途槽位绑定。 */
  async function saveSlotBinding(slot: ModelSlotKey, modelConfigId: number | null) {
    if (slot === 'image_generation') {
      await updateImageModelBinding({ scope: scope.value, model_config_id: modelConfigId })
    } else {
      await updateChatModelBinding(slot, { scope: scope.value, model_config_id: modelConfigId })
    }
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: ['ai-slot-bindings'] }),
      queryClient.invalidateQueries({ queryKey: ['agents'] }),
    ])
  }

  /** 向导式创建连接，并依次启用选中模型与可选默认用途绑定。 */
  async function createConnectionWithModels(input: WizardCreateConnectionInput) {
    const targetScope = scope.value
    try {
      let createdProviderId: number
      if (input.domain === 'chat') {
        const endpointMode = input.endpointMode === 'fixed' ? 'fixed' : 'follow_default'
        const payload: ChatProviderConfigCreate = {
          name: input.name.trim(),
          scope: targetScope,
          catalog_provider_key: input.providerKey,
          endpoint_mode: endpointMode,
          base_url: endpointMode === 'fixed' ? (input.baseUrl.trim() || null) : null,
          ...(input.copyFrom
            ? { copy_api_key_from: input.copyFrom }
            : { api_key: input.apiKey.trim() || null }),
        }
        const provider = await createChatProviderConfig(payload)
        createdProviderId = provider.id
      } else {
        const payload: ImageProviderConfigCreate = {
          name: input.name.trim(),
          scope: targetScope,
          provider_key: input.providerKey,
          base_url: input.baseUrl.trim() || null,
          ...(input.copyFrom
            ? { copy_api_key_from: input.copyFrom }
            : { api_key: input.apiKey.trim() || null }),
        }
        const provider = await createImageProviderConfig(payload)
        createdProviderId = provider.id
      }

      const createdChatModels: ChatModelConfigItem[] = []
      const createdImageModels: ImageModelConfigItem[] = []
      for (const item of input.selectedModels) {
        if (input.domain === 'chat') {
          const created = await createChatModelConfig({
            name: item.name,
            scope: targetScope,
            provider_config_id: createdProviderId,
            model_id: item.modelId,
          })
          createdChatModels.push(created)
        } else {
          const created = await createImageModelConfig({
            name: item.name,
            scope: targetScope,
            provider_config_id: createdProviderId,
            model_id: item.modelId,
          })
          createdImageModels.push(created)
        }
      }

      const createdCount = input.domain === 'chat' ? createdChatModels.length : createdImageModels.length
      if (createdCount > 0) {
        for (const slot of input.bindSlots) {
          if (slot === 'image_generation' && input.domain === 'image') {
            await updateImageModelBinding({ scope: targetScope, model_config_id: createdImageModels[0].id })
          } else if (slot === 'agent_coordinator' && input.domain === 'chat') {
            const matched = createdChatModels.find(model => Boolean(model.capability?.supports_tool_call))
            if (matched) {
              await updateChatModelBinding(slot, { scope: targetScope, model_config_id: matched.id })
            }
          } else if (slot === 'image_understanding' && input.domain === 'chat') {
            const matched = createdChatModels.find(model => Boolean(model.capability?.supports_image_input))
            if (matched) {
              await updateChatModelBinding(slot, { scope: targetScope, model_config_id: matched.id })
            }
          }
        }
      }

      return { createdProviderId, createdCount }
    } finally {
      await invalidateAll()
    }
  }

  /** 更新连接配置。 */
  async function updateConnection(
    domain: ModelDomain,
    id: number,
    payload: ChatProviderConfigUpdate | ImageProviderConfigUpdate,
  ) {
    if (domain === 'chat') {
      await updateChatProviderConfig(id, payload as ChatProviderConfigUpdate)
    } else {
      await updateImageProviderConfig(id, payload as ImageProviderConfigUpdate)
    }
    await invalidateAll()
  }

  /** 删除连接配置。 */
  async function removeConnection(domain: ModelDomain, id: number) {
    if (domain === 'chat') {
      await deleteChatProviderConfig(id)
    } else {
      await deleteImageProviderConfig(id)
    }
    await invalidateAll()
  }

  /** 新建或更新单个模型配置。 */
  async function saveModel(
    domain: ModelDomain,
    id: number | null,
    payload: ChatModelConfigCreate | ChatModelConfigUpdate | ImageModelConfigCreate | ImageModelConfigUpdate,
  ) {
    if (domain === 'chat') {
      if (id === null) {
        await createChatModelConfig(payload as ChatModelConfigCreate)
      } else {
        await updateChatModelConfig(id, payload as ChatModelConfigUpdate)
      }
    } else if (id === null) {
      await createImageModelConfig(payload as ImageModelConfigCreate)
    } else {
      await updateImageModelConfig(id, payload as ImageModelConfigUpdate)
    }
    await invalidateAll()
  }

  /** 删除单个模型配置。 */
  async function removeModel(domain: ModelDomain, id: number) {
    if (domain === 'chat') {
      await deleteChatModelConfig(id)
    } else {
      await deleteImageModelConfig(id)
    }
    await invalidateAll()
  }

  return {
    scope,
    chatCatalogProviders,
    imageCatalogProviders,
    catalogSyncState,
    chatProviders,
    imageProviders,
    chatModels,
    imageModels,
    slotBindings,
    connectionGroups,
    isLoading,
    hasError,
    getKeyReuseCandidates,
    fetchChatCatalogModels,
    invalidateAll,
    syncCatalog,
    saveSlotBinding,
    createConnectionWithModels,
    updateConnection,
    removeConnection,
    saveModel,
    removeModel,
  }
}
