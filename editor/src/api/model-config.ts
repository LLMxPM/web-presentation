/**
 * 文件功能：直接基于 OpenAPI 生成类型封装聊天/生图目录、连接、模型配置、密钥复用与槽位绑定接口。
 */
import { http } from '@/api/http'
import type {
  AiLlmConfigScope,
  ApiKeyCopySource,
  ChatBindingItem,
  ChatBindingUpdate,
  ChatModelCatalogItem,
  ChatModelConfigCreate,
  ChatModelConfigItem,
  ChatModelConfigUpdate,
  ChatProviderCatalogItem,
  ChatProviderConfigCreate,
  ChatProviderConfigItem,
  ChatProviderConfigUpdate,
  EffectiveBudgetItem,
  ImageBindingItem,
  ImageBindingUpdate,
  ImageModelConfigCreate,
  ImageModelConfigItem,
  ImageModelConfigUpdate,
  ImageProviderCatalogItem,
  ImageProviderConfigCreate,
  ImageProviderConfigItem,
  ImageProviderConfigUpdate,
  MessageResponse,
  ModelCatalogSyncItem,
  ReasoningChoicesItem,
} from '@/types/api.generated'

export type {
  AiLlmConfigScope,
  ApiKeyCopySource,
  ChatBindingItem,
  ChatBindingUpdate,
  ChatModelCatalogItem,
  ChatModelConfigCreate,
  ChatModelConfigItem,
  ChatModelConfigUpdate,
  ChatProviderCatalogItem,
  ChatProviderConfigCreate,
  ChatProviderConfigItem,
  ChatProviderConfigUpdate,
  EffectiveBudgetItem,
  ImageBindingItem,
  ImageBindingUpdate,
  ImageModelConfigCreate,
  ImageModelConfigItem,
  ImageModelConfigUpdate,
  ImageProviderCatalogItem,
  ImageProviderConfigCreate,
  ImageProviderConfigItem,
  ImageProviderConfigUpdate,
  ModelCatalogSyncItem,
  ReasoningChoicesItem,
}

export type ChatSlotName = 'agent_coordinator' | 'image_understanding'

/** 描述图片注册表返回的单个模型能力结构。 */
export interface ImageRegistryModelSpec {
  model_id: string
  label: string
  operations: Array<'generate' | 'edit'>
  aspect_ratios: string[]
  resolution_tiers: string[]
  quality_options: string[]
  max_reference_images: number
  max_output_count: number
  supports_mask: boolean
  advanced_schema: Record<string, unknown>
  advanced_defaults: Record<string, unknown>
  allow_custom_model_id: boolean
}

/** 查询当前支持协议的 Models.dev 聊天供应商目录。 */
export async function listChatProviderCatalog(query?: string): Promise<ChatProviderCatalogItem[]> {
  const { data } = await http.get<ChatProviderCatalogItem[]>('/ai/chat-provider-catalog', { params: { query } })
  return data
}

/** 分页拉取指定聊天供应商下的 Models.dev 模型列表。 */
export async function listChatModelCatalog(providerKey: string, query?: string): Promise<ChatModelCatalogItem[]> {
  const items: ChatModelCatalogItem[] = []
  const pageSize = 200
  for (let offset = 0; offset < 2_000; offset += pageSize) {
    const { data } = await http.get<ChatModelCatalogItem[]>(`/ai/chat-provider-catalog/${providerKey}/models`, {
      params: { query, offset, limit: pageSize },
    })
    items.push(...data)
    if (data.length < pageSize) break
  }
  return items
}

/** 读取 Models.dev 目录同步状态。 */
export async function getModelCatalogSyncState(): Promise<ModelCatalogSyncItem> {
  const { data } = await http.get<ModelCatalogSyncItem>('/ai/model-catalog-sync')
  return data
}

/** 管理员手动刷新 Models.dev 目录缓存。 */
export async function refreshModelCatalog(): Promise<ModelCatalogSyncItem> {
  const { data } = await http.post<ModelCatalogSyncItem>('/ai/model-catalog-sync')
  return data
}

/** 列出当前用户可见（个人 + 全局）的聊天供应商连接。 */
export async function listChatProviderConfigs(): Promise<ChatProviderConfigItem[]> {
  const { data } = await http.get<ChatProviderConfigItem[]>('/ai/chat-provider-configs')
  return data
}

/** 创建聊天供应商连接，支持手填 API Key 或同范围复用已有连接密钥。 */
export async function createChatProviderConfig(payload: ChatProviderConfigCreate): Promise<ChatProviderConfigItem> {
  const { data } = await http.post<ChatProviderConfigItem>('/ai/chat-provider-configs', payload)
  return data
}

/** 更新聊天供应商连接名称、地址、密钥或状态。 */
export async function updateChatProviderConfig(
  id: number,
  payload: ChatProviderConfigUpdate,
): Promise<ChatProviderConfigItem> {
  const { data } = await http.patch<ChatProviderConfigItem>(`/ai/chat-provider-configs/${id}`, payload)
  return data
}

/** 删除未被聊天模型引用的聊天供应商连接。 */
export async function deleteChatProviderConfig(id: number): Promise<MessageResponse> {
  const { data } = await http.delete<MessageResponse>(`/ai/chat-provider-configs/${id}`)
  return data
}

/** 列出当前用户可见（个人 + 全局）的聊天模型配置。 */
export async function listChatModelConfigs(): Promise<ChatModelConfigItem[]> {
  const { data } = await http.get<ChatModelConfigItem[]>('/ai/chat-model-configs')
  return data
}

/** 创建聊天模型配置。 */
export async function createChatModelConfig(payload: ChatModelConfigCreate): Promise<ChatModelConfigItem> {
  const { data } = await http.post<ChatModelConfigItem>('/ai/chat-model-configs', payload)
  return data
}

/** 更新聊天模型配置。 */
export async function updateChatModelConfig(
  id: number,
  payload: ChatModelConfigUpdate,
): Promise<ChatModelConfigItem> {
  const { data } = await http.patch<ChatModelConfigItem>(`/ai/chat-model-configs/${id}`, payload)
  return data
}

/** 删除聊天模型配置。 */
export async function deleteChatModelConfig(id: number): Promise<MessageResponse> {
  const { data } = await http.delete<MessageResponse>(`/ai/chat-model-configs/${id}`)
  return data
}

/** 读取指定聊天槽位绑定；省略 scope 返回个人优先的生效值，指定 scope 返回原始绑定。 */
export async function getChatModelBinding(slot: ChatSlotName, scope?: AiLlmConfigScope): Promise<ChatBindingItem> {
  const { data } = await http.get<ChatBindingItem>(`/ai/chat-model-bindings/${slot}`, {
    params: scope ? { scope } : undefined,
  })
  return data
}

/** 更新指定聊天槽位绑定。 */
export async function updateChatModelBinding(
  slot: ChatSlotName,
  payload: ChatBindingUpdate,
): Promise<ChatBindingItem> {
  const { data } = await http.put<ChatBindingItem>(`/ai/chat-model-bindings/${slot}`, payload)
  return data
}

/** 查询代码注册的图片生成供应商与模型目录。 */
export async function listImageProviderCatalog(): Promise<ImageProviderCatalogItem[]> {
  const { data } = await http.get<ImageProviderCatalogItem[]>('/ai/image-provider-catalog')
  return data
}

/** 列出当前用户可见（个人 + 全局）的图片供应商连接。 */
export async function listImageProviderConfigs(): Promise<ImageProviderConfigItem[]> {
  const { data } = await http.get<ImageProviderConfigItem[]>('/ai/image-provider-configs')
  return data
}

/** 创建图片供应商连接，支持同范围安全复用已有连接密钥。 */
export async function createImageProviderConfig(payload: ImageProviderConfigCreate): Promise<ImageProviderConfigItem> {
  const { data } = await http.post<ImageProviderConfigItem>('/ai/image-provider-configs', payload)
  return data
}

/** 更新图片供应商连接。 */
export async function updateImageProviderConfig(
  id: number,
  payload: ImageProviderConfigUpdate,
): Promise<ImageProviderConfigItem> {
  const { data } = await http.patch<ImageProviderConfigItem>(`/ai/image-provider-configs/${id}`, payload)
  return data
}

/** 删除未被图片模型引用的图片供应商连接。 */
export async function deleteImageProviderConfig(id: number): Promise<MessageResponse> {
  const { data } = await http.delete<MessageResponse>(`/ai/image-provider-configs/${id}`)
  return data
}

/** 列出当前用户可见（个人 + 全局）的图片模型配置。 */
export async function listImageModelConfigs(): Promise<ImageModelConfigItem[]> {
  const { data } = await http.get<ImageModelConfigItem[]>('/ai/image-model-configs')
  return data
}

/** 创建图片模型配置。 */
export async function createImageModelConfig(payload: ImageModelConfigCreate): Promise<ImageModelConfigItem> {
  const { data } = await http.post<ImageModelConfigItem>('/ai/image-model-configs', payload)
  return data
}

/** 更新图片模型配置。 */
export async function updateImageModelConfig(
  id: number,
  payload: ImageModelConfigUpdate,
): Promise<ImageModelConfigItem> {
  const { data } = await http.patch<ImageModelConfigItem>(`/ai/image-model-configs/${id}`, payload)
  return data
}

/** 删除图片模型配置。 */
export async function deleteImageModelConfig(id: number): Promise<MessageResponse> {
  const { data } = await http.delete<MessageResponse>(`/ai/image-model-configs/${id}`)
  return data
}

/** 读取图片生成槽位绑定；省略 scope 返回个人优先的生效值，指定 scope 返回原始绑定。 */
export async function getImageModelBinding(scope?: AiLlmConfigScope): Promise<ImageBindingItem> {
  const { data } = await http.get<ImageBindingItem>('/ai/image-model-bindings/image_generation', {
    params: scope ? { scope } : undefined,
  })
  return data
}

/** 更新图片生成槽位绑定。 */
export async function updateImageModelBinding(payload: ImageBindingUpdate): Promise<ImageBindingItem> {
  const { data } = await http.put<ImageBindingItem>('/ai/image-model-bindings/image_generation', payload)
  return data
}
