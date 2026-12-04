/**
 * 文件功能：验证 model-config API 模块的直连端点、分页拉取和范围参数传递。
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'

const { getMock, postMock, putMock } = vi.hoisted(() => ({
  getMock: vi.fn(),
  postMock: vi.fn(),
  putMock: vi.fn(),
}))

vi.mock('@/api/http', () => ({
  http: {
    get: getMock,
    post: postMock,
    patch: vi.fn(),
    put: putMock,
    delete: vi.fn(),
  },
}))

import {
  createImageProviderConfig,
  getChatModelBinding,
  getImageModelBinding,
  listChatModelCatalog,
  updateChatModelBinding,
} from '@/api/model-config'

describe('model-config API', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('listChatModelCatalog 应按 200 条分页聚合目录模型直至不足一页', async () => {
    const firstPage = Array.from({ length: 200 }, (_, index) => ({
      provider_key: 'openai',
      model_id: `model-${index}`,
      name: `Model ${index}`,
      protocol_key: 'openai_chat',
      catalog_version: 'v1',
    }))
    getMock
      .mockResolvedValueOnce({ data: firstPage })
      .mockResolvedValueOnce({ data: [{ provider_key: 'openai', model_id: 'model-last', name: 'Last', protocol_key: 'openai_chat', catalog_version: 'v1' }] })

    const result = await listChatModelCatalog('openai', 'gpt')
    expect(result).toHaveLength(201)
    expect(getMock).toHaveBeenNthCalledWith(1, '/ai/chat-provider-catalog/openai/models', {
      params: { query: 'gpt', offset: 0, limit: 200 },
    })
    expect(getMock).toHaveBeenNthCalledWith(2, '/ai/chat-provider-catalog/openai/models', {
      params: { query: 'gpt', offset: 200, limit: 200 },
    })
  })

  it('槽位读写应透传明确 scope，避免平台管理页混入个人绑定', async () => {
    getMock.mockResolvedValueOnce({ data: { slot: 'agent_coordinator', binding_ready: false } })
    getMock.mockResolvedValueOnce({ data: { slot: 'image_generation', binding_ready: false } })
    putMock.mockResolvedValueOnce({ data: { slot: 'agent_coordinator', binding_ready: true } })

    await getChatModelBinding('agent_coordinator', 'global')
    await getImageModelBinding('global')
    await updateChatModelBinding('agent_coordinator', { scope: 'global', model_config_id: 9 })

    expect(getMock).toHaveBeenNthCalledWith(1, '/ai/chat-model-bindings/agent_coordinator', { params: { scope: 'global' } })
    expect(getMock).toHaveBeenNthCalledWith(2, '/ai/image-model-bindings/image_generation', { params: { scope: 'global' } })
    expect(putMock).toHaveBeenCalledWith('/ai/chat-model-bindings/agent_coordinator', {
      scope: 'global',
      model_config_id: 9,
    })
  })

  it('创建供应商支持透传 copy_api_key_from 复用同范围密钥', async () => {
    postMock.mockResolvedValueOnce({ data: { id: 12, provider_key: 'openai_image', has_api_key: true } })
    await createImageProviderConfig({
      name: 'OpenAI 生图',
      scope: 'personal',
      provider_key: 'openai_image',
      copy_api_key_from: { domain: 'chat', provider_config_id: 3 },
    })

    expect(postMock).toHaveBeenCalledWith('/ai/image-provider-configs', {
      name: 'OpenAI 生图',
      scope: 'personal',
      provider_key: 'openai_image',
      copy_api_key_from: { domain: 'chat', provider_config_id: 3 },
    })
  })
})
