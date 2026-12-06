/**
 * 文件功能：定义模型连接工作台共享类型、厂商推荐密钥配对规则与能力标签格式化纯函数。
 */
import type {
  AiLlmConfigScope,
  ChatModelConfigItem,
  ChatProviderConfigItem,
  ImageModelConfigItem,
  ImageProviderConfigItem,
  ImageRegistryModelSpec,
} from '@/api/model-config'

export type ModelDomain = 'chat' | 'image'
export type ModelSlotKey = 'agent_coordinator' | 'image_understanding' | 'image_generation'
export type DomainFilter = 'all' | ModelDomain
export type ScopeFilter = 'all' | AiLlmConfigScope

export interface KeyReuseCandidate {
  key: string
  domain: ModelDomain
  providerConfigId: number
  name: string
  providerKey: string
  providerName: string
  apiKeyMasked: string | null
  recommended: boolean
}

export interface ChatConnectionGroup {
  key: string
  domain: 'chat'
  provider: ChatProviderConfigItem
  models: ChatModelConfigItem[]
}

export interface ImageConnectionGroup {
  key: string
  domain: 'image'
  provider: ImageProviderConfigItem
  models: ImageModelConfigItem[]
}

export type ConnectionGroup = ChatConnectionGroup | ImageConnectionGroup

const CROSS_DOMAIN_PAIRS: Record<string, string[]> = {
  openai: ['openai_image'],
  openrouter: ['openrouter_image'],
  alibaba: ['dashscope_image'],
  'alibaba-cn': ['dashscope_image'],
  openai_image: ['openai'],
  openrouter_image: ['openrouter'],
  dashscope_image: ['alibaba', 'alibaba-cn'],
}

/** 判断已有连接是否与目标供应商属于同厂商，用于密钥复用下拉置顶推荐。 */
export function isRecommendedKeyPair(
  sourceDomain: ModelDomain,
  sourceProviderKey: string,
  targetDomain: ModelDomain,
  targetProviderKey: string | null,
): boolean {
  if (!targetProviderKey) return false
  if (sourceDomain === targetDomain) {
    return sourceProviderKey === targetProviderKey
  }
  return (CROSS_DOMAIN_PAIRS[targetProviderKey] ?? []).includes(sourceProviderKey)
}

/** 将大整数 token 数量压缩为紧凑展示文本（例如 128K / 1M）。 */
export function formatTokenCompact(tokens: number | null | undefined): string {
  if (!tokens || tokens <= 0) return '—'
  if (tokens >= 1_000_000 && tokens % 1_000_000 === 0) return `${tokens / 1_000_000}M`
  if (tokens >= 1_000) return `${Math.round(tokens / 1_000)}K`
  return String(tokens)
}

/** 生成聊天模型精简能力文本列表，供列表副行点分隔展示。 */
export function getChatCapabilityLabels(model: ChatModelConfigItem): string[] {
  const labels: string[] = []
  const capability = model.capability ?? {}
  if (capability.supports_tool_call) labels.push('Tool Call')
  if (capability.supports_image_input) labels.push('图片输入')
  if (model.reasoning_choices?.supported) labels.push('支持推理')
  const inputText = formatTokenCompact(model.effective_budget?.input_tokens)
  if (inputText !== '—') {
    labels.push(`输入 ${inputText}`)
  }
  return labels
}

/** 生成图片模型精简能力文本列表，无额外特征时返回空数组。 */
export function getImageCapabilityLabels(model: ImageModelConfigItem): string[] {
  const labels: string[] = []
  const capability = model.capability as Record<string, unknown> | undefined
  if (Array.isArray(capability?.operations) && capability.operations.includes('edit')) {
    labels.push('支持编辑')
  }
  if (capability?.supports_mask) labels.push('支持蒙版')
  if (typeof capability?.max_reference_images === 'number' && capability.max_reference_images > 0) {
    labels.push(`最多 ${capability.max_reference_images} 张参考图`)
  }
  return labels
}

/** 生成聊天模型行展示的能力摘要标签。 */
export function getChatCapabilityBadges(model: ChatModelConfigItem): Array<{ label: string; tone: 'accent' | 'success' | 'info' | 'neutral' }> {
  const badges: Array<{ label: string; tone: 'accent' | 'success' | 'info' | 'neutral' }> = []
  const capability = model.capability ?? {}
  if (capability.supports_tool_call) badges.push({ label: 'Tool Call', tone: 'info' })
  if (capability.supports_image_input) badges.push({ label: '图片输入', tone: 'success' })
  if (model.reasoning_choices?.supported) badges.push({ label: '支持推理', tone: 'accent' })
  badges.push({
    label: `输入 ${formatTokenCompact(model.effective_budget?.input_tokens)}`,
    tone: 'neutral',
  })
  return badges
}

/** 将后端图片目录中的动态记录规范化为类型安全的模型规格数组。 */
export function normalizeImageRegistrySpecs(rawModels: Array<Record<string, unknown>>): ImageRegistryModelSpec[] {
  return rawModels
    .filter(item => typeof item?.model_id === 'string' && item.model_id.trim().length > 0)
    .map(item => ({
      model_id: String(item.model_id),
      label: typeof item.label === 'string' && item.label.trim() ? item.label : String(item.model_id),
      operations: Array.isArray(item.operations)
        ? (item.operations.filter(op => op === 'generate' || op === 'edit') as Array<'generate' | 'edit'>)
        : ['generate'],
      aspect_ratios: Array.isArray(item.aspect_ratios) ? item.aspect_ratios.map(String) : [],
      resolution_tiers: Array.isArray(item.resolution_tiers) ? item.resolution_tiers.map(String) : [],
      quality_options: Array.isArray(item.quality_options) ? item.quality_options.map(String) : [],
      max_reference_images: typeof item.max_reference_images === 'number' ? item.max_reference_images : 0,
      max_output_count: typeof item.max_output_count === 'number' ? item.max_output_count : 1,
      supports_mask: Boolean(item.supports_mask),
      advanced_schema: (item.advanced_schema && typeof item.advanced_schema === 'object' ? item.advanced_schema : {}) as Record<string, unknown>,
      advanced_defaults: (item.advanced_defaults && typeof item.advanced_defaults === 'object' ? item.advanced_defaults : {}) as Record<string, unknown>,
      allow_custom_model_id: Boolean(item.allow_custom_model_id),
    }))
}

/** 解析高级配置或能力覆盖 JSON 文本；空文本按空对象处理，非对象值抛出错误提示。 */
export function parseJsonObjectInput(raw: string, fieldLabel: string): { value: Record<string, unknown> | null; error: string } {
  const trimmed = raw.trim()
  if (!trimmed) return { value: {}, error: '' }
  try {
    const parsed = JSON.parse(trimmed)
    if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) {
      return { value: null, error: `${fieldLabel}必须是 JSON 对象` }
    }
    return { value: parsed as Record<string, unknown>, error: '' }
  } catch {
    return { value: null, error: `${fieldLabel}不是合法的 JSON 格式` }
  }
}
