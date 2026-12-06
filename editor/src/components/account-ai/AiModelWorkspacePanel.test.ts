/**
 * 文件功能：测试模型连接工作台（AiModelWorkspacePanel）的向导建连、同范围密钥复用推荐、三槽位独立保存与全局只读隔离。
 */
import { fireEvent, render, screen, waitFor, within } from '@testing-library/vue'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import AiModelWorkspacePanel from '@/components/account-ai/AiModelWorkspacePanel.vue'

const apiMocks = vi.hoisted(() => ({
  listChatProviderCatalog: vi.fn(),
  listChatModelCatalog: vi.fn(),
  listImageProviderCatalog: vi.fn(),
  getModelCatalogSyncState: vi.fn(),
  refreshModelCatalog: vi.fn(),
  listChatProviderConfigs: vi.fn(),
  createChatProviderConfig: vi.fn(),
  updateChatProviderConfig: vi.fn(),
  deleteChatProviderConfig: vi.fn(),
  listChatModelConfigs: vi.fn(),
  createChatModelConfig: vi.fn(),
  updateChatModelConfig: vi.fn(),
  deleteChatModelConfig: vi.fn(),
  getChatModelBinding: vi.fn(),
  updateChatModelBinding: vi.fn(),
  listImageProviderConfigs: vi.fn(),
  createImageProviderConfig: vi.fn(),
  updateImageProviderConfig: vi.fn(),
  deleteImageProviderConfig: vi.fn(),
  listImageModelConfigs: vi.fn(),
  createImageModelConfig: vi.fn(),
  updateImageModelConfig: vi.fn(),
  deleteImageModelConfig: vi.fn(),
  getImageModelBinding: vi.fn(),
  updateImageModelBinding: vi.fn(),
}))

vi.mock('@/api/model-config', () => apiMocks)

vi.mock('@/utils/message', () => ({
  Message: { error: vi.fn(), success: vi.fn() },
  createConfirm: vi.fn(() => Promise.resolve(true)),
}))

function renderPanel(scope: 'personal' | 'global' = 'personal') {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  })
  return render(AiModelWorkspacePanel, {
    props: { scope },
    global: {
      plugins: [[VueQueryPlugin, { queryClient }]],
      stubs: {
        teleport: true,
        UiSelect: {
          props: ['modelValue', 'options', 'disabled', 'id'],
          emits: ['update:modelValue'],
          template: `<select :id="id" :value="modelValue ?? ''" :disabled="disabled" @change="$emit('update:modelValue', $event.target.value ? (/^\\d+$/.test($event.target.value) ? Number($event.target.value) : $event.target.value) : null)"><option v-for="opt in options" :key="String(opt.value)" :value="opt.value">{{ opt.label }}</option></select>`,
        },
        UiCombobox: {
          props: ['modelValue', 'options', 'placeholder', 'id'],
          emits: ['update:modelValue'],
          template: `<select :id="id" :aria-label="id ? undefined : (placeholder || '选择模型')" :value="modelValue ?? ''" @change="$emit('update:modelValue', $event.target.value ? (/^\\d+$/.test($event.target.value) ? Number($event.target.value) : $event.target.value) : null)"><option value="">{{ placeholder || '选择模型' }}</option><option v-for="opt in options" :key="String(opt.value)" :value="opt.value">{{ opt.label }}</option></select>`,
        },
      },
    },
  })
}

describe('AiModelWorkspacePanel', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    apiMocks.listChatProviderCatalog.mockResolvedValue([
      {
        provider_key: 'openai',
        name: 'OpenAI',
        protocol_key: 'openai_chat',
        default_base_url: 'https://api.openai.com/v1',
        catalog_version: '2026.10.01',
      },
    ])
    apiMocks.listChatModelCatalog.mockResolvedValue([
      {
        provider_key: 'openai',
        model_id: 'gpt-4.1-mini',
        name: 'GPT-4.1 Mini',
        protocol_key: 'openai_chat',
        supports_tool_call: true,
        input_modalities: ['text', 'image'],
        context_tokens: 1000000,
      },
    ])
    apiMocks.listImageProviderCatalog.mockResolvedValue([
      {
        provider_key: 'openai_image',
        name: 'OpenAI Image',
        docs_url: 'https://platform.openai.com',
        default_base_url: 'https://api.openai.com/v1',
        requires_base_url: false,
        models: [
          {
            model_id: 'gpt-image-1',
            label: 'GPT Image 1',
            operations: ['generate', 'edit'],
            supports_mask: true,
            allow_custom_model_id: false,
          },
        ],
      },
    ])
    apiMocks.getModelCatalogSyncState.mockResolvedValue({
      catalog_version: '2026.10.01',
      last_attempt_at: null,
      last_success_at: null,
      last_error: null,
      syncing: false,
    })
    apiMocks.listChatProviderConfigs.mockResolvedValue([
      {
        id: 1,
        scope: 'personal',
        editable: true,
        name: '我的 OpenAI',
        provider_key: 'openai',
        provider_name: 'OpenAI',
        protocol_key: 'openai_chat',
        has_api_key: true,
        api_key_masked: 'sk-****8888',
        status: 'active',
      },
      {
        id: 2,
        scope: 'global',
        editable: false,
        name: '平台公共 OpenAI',
        provider_key: 'openai',
        provider_name: 'OpenAI',
        protocol_key: 'openai_chat',
        has_api_key: true,
        api_key_masked: 'sk-****9999',
        status: 'active',
      },
    ])
    apiMocks.listImageProviderConfigs.mockResolvedValue([])
    apiMocks.listChatModelConfigs.mockResolvedValue([
      {
        id: 11,
        scope: 'personal',
        editable: true,
        name: '个人 GPT',
        provider_config_id: 1,
        provider_name: 'OpenAI',
        provider_key: 'openai',
        protocol_key: 'openai_chat',
        model_id: 'gpt-4.1-mini',
        capability: { supports_tool_call: true, supports_image_input: true },
        capability_override: {},
        advanced_config: {},
        effective_budget: {
          budget_policy_version: 'v1',
          context_tokens: 1000000,
          input_tokens: 968000,
          output_tokens: 32000,
          request_output_tokens: 32000,
          required_model_context_tokens: 1000000,
          compression_trigger_tokens: 500000,
          compression_target_tokens: 50000,
        },
        reasoning_choices: {
          supported: false,
          modes: ['auto'],
          effort_options: [],
          budget_min: null,
          budget_max: null,
          supports_explicit_disable: false,
        },
        status: 'active',
      },
      {
        id: 21,
        scope: 'global',
        editable: false,
        name: '全局共享 GPT',
        provider_config_id: 2,
        provider_name: 'OpenAI',
        provider_key: 'openai',
        protocol_key: 'openai_chat',
        model_id: 'gpt-4.1',
        capability: { supports_tool_call: true, supports_image_input: false },
        capability_override: {},
        advanced_config: {},
        effective_budget: {
          budget_policy_version: 'v1',
          context_tokens: 1000000,
          input_tokens: 968000,
          output_tokens: 32000,
          request_output_tokens: 32000,
          required_model_context_tokens: 1000000,
          compression_trigger_tokens: 500000,
          compression_target_tokens: 50000,
        },
        reasoning_choices: {
          supported: false,
          modes: ['auto'],
          effort_options: [],
          budget_min: null,
          budget_max: null,
          supports_explicit_disable: false,
        },
        status: 'active',
      },
    ])
    apiMocks.listImageModelConfigs.mockResolvedValue([])
    apiMocks.getChatModelBinding.mockImplementation(async (slot: string) => (
      slot === 'agent_coordinator'
        ? {
            slot: 'agent_coordinator',
            slot_label: '内容助手',
            model_config_id: 21,
            model_name: '全局共享 GPT',
            provider_config_id: 2,
            provider_config_name: '平台公共 OpenAI',
            provider_key: 'openai',
            provider_name: 'OpenAI',
            model_id: 'gpt-4.1',
            binding_ready: true,
            inherited_from_global: true,
          }
        : {
            slot,
            slot_label: '图片理解',
            model_config_id: null,
            binding_ready: false,
            inherited_from_global: false,
          }
    ))
    apiMocks.getImageModelBinding.mockResolvedValue({
      slot: 'image_generation',
      slot_label: '图片生成',
      model_config_id: null,
      binding_ready: false,
      inherited_from_global: false,
    })
  })

  it('个人工作台继承全局槽位时下拉草稿应保持为 null 避免保存误传全局模型 ID，且全局连接保持只读', async () => {
    apiMocks.updateChatModelBinding.mockResolvedValue({
      slot: 'agent_coordinator',
      slot_label: '内容助手',
      model_config_id: null,
      binding_ready: false,
      inherited_from_global: false,
    })

    renderPanel('personal')

    await waitFor(() => {
      expect(screen.getByText('我的 OpenAI')).toBeTruthy()
      expect(screen.getByText('平台公共 OpenAI')).toBeTruthy()
    })

    // 继承全局默认时展示"继承全局"徽章，并且内容助手草稿值为空而非全局 ID 21
    expect(screen.getByText('继承全局')).toBeTruthy()
    const coordinatorSelect = screen.getByLabelText('继承全局默认（可选个人模型覆盖）') as HTMLSelectElement
    expect(coordinatorSelect.value).toBe('')

    const coordinatorRow = screen.getByText('内容助手').closest('tr')!
    await fireEvent.click(within(coordinatorRow).getByRole('button', { name: '保存' }))
    await waitFor(() => {
      expect(apiMocks.updateChatModelBinding).toHaveBeenCalledWith('agent_coordinator', {
        scope: 'personal',
        model_config_id: null,
      })
    })

    // 全局连接卡片下仅保留「查看」按钮，无「编辑」「删除」「添加模型」
    const globalCard = screen.getByText('平台公共 OpenAI').closest('article')!
    expect(within(globalCard).getAllByRole('button', { name: '查看' }).length).toBeGreaterThanOrEqual(1)
    expect(within(globalCard).queryByRole('button', { name: '编辑' })).toBeNull()
    expect(within(globalCard).queryByRole('button', { name: '删除' })).toBeNull()
    expect(within(globalCard).queryByRole('button', { name: '添加模型' })).toBeNull()
  })

  it('添加生图连接向导应仅提供同范围可复用连接且同厂商推荐置顶，并支持批量建模型与绑定槽位', async () => {
    apiMocks.createImageProviderConfig.mockResolvedValue({
      id: 30,
      scope: 'personal',
      editable: true,
      name: '个人 OpenAI 生图',
      provider_key: 'openai_image',
      provider_name: 'OpenAI Image',
      has_api_key: true,
      api_key_masked: 'sk-****8888',
      status: 'active',
    })
    apiMocks.createImageModelConfig.mockResolvedValue({
      id: 31,
      scope: 'personal',
      editable: true,
      name: 'GPT Image 1',
      provider_config_id: 30,
      provider_name: 'OpenAI Image',
      provider_key: 'openai_image',
      model_id: 'gpt-image-1',
      capability: { operations: ['generate', 'edit'], supports_mask: true },
      advanced_config: {},
      status: 'active',
    })
    apiMocks.updateImageModelBinding.mockResolvedValue({
      slot: 'image_generation',
      model_config_id: 31,
      binding_ready: true,
      inherited_from_global: false,
    })

    renderPanel('personal')
    await waitFor(() => expect(screen.getByText('我的 OpenAI')).toBeTruthy())

    await fireEvent.click(screen.getByRole('button', { name: '添加连接' }))
    await waitFor(() => expect(screen.getByRole('heading', { name: '添加模型连接' })).toBeTruthy())

    // 切换领域到图片生成
    await fireEvent.update(screen.getByLabelText('模型领域'), 'image')

    // 切换密钥策略为复用已有连接密钥，确认只出现了个人 OpenAI（且带有[推荐]标记），不出现全局连接
    await fireEvent.click(screen.getByRole('radio', { name: '复用已有连接密钥' }))
    const reuseSelect = screen.getByLabelText(/选择同范围已有连接/) as HTMLSelectElement
    const optionTexts = Array.from(reuseSelect.options).map(opt => opt.textContent ?? '')
    expect(optionTexts.some(text => text.includes('[推荐] 我的 OpenAI'))).toBe(true)
    expect(optionTexts.some(text => text.includes('平台公共 OpenAI'))).toBe(false)

    // 勾选目录中的 gpt-image-1 与绑定图片生成默认用途
    const imageCheckbox = screen.getByText('gpt-image-1').closest('label')!.querySelector('button[role="checkbox"]')!
    await fireEvent.click(imageCheckbox)
    const bindImageCheckbox = screen.getByText('图片生成', { selector: 'span' }).closest('label')!.querySelector('button[role="checkbox"]')!
    await fireEvent.click(bindImageCheckbox)

    await fireEvent.click(screen.getByRole('button', { name: '创建连接并启用 1 个模型' }))

    await waitFor(() => {
      expect(apiMocks.createImageProviderConfig).toHaveBeenCalledWith(
        expect.objectContaining({
          scope: 'personal',
          provider_key: 'openai_image',
          copy_api_key_from: { domain: 'chat', provider_config_id: 1 },
        }),
      )
      expect(apiMocks.createImageModelConfig).toHaveBeenCalledWith(
        expect.objectContaining({
          scope: 'personal',
          provider_config_id: 30,
          model_id: 'gpt-image-1',
        }),
      )
      expect(apiMocks.updateImageModelBinding).toHaveBeenCalledWith({
        scope: 'personal',
        model_config_id: 31,
      })
    })
  })

  it('聊天连接向导支持跟随目录默认与固定地址切换，编辑页支持模式互转', async () => {
    apiMocks.listChatProviderConfigs.mockResolvedValue([
      {
        id: 1,
        scope: 'personal',
        editable: true,
        name: '我的 OpenAI',
        provider_key: 'openai',
        provider_name: 'OpenAI',
        protocol_key: 'openai_responses',
        endpoint_mode: 'follow_default',
        base_url: null,
        default_base_url: 'https://api.openai.com/v1',
        has_api_key: true,
        api_key_masked: 'sk-****8888',
        status: 'active',
      },
    ])
    apiMocks.createChatProviderConfig.mockResolvedValue({
      id: 40,
      scope: 'personal',
      editable: true,
      name: '默认模式 OpenAI',
      provider_key: 'openai',
      provider_name: 'OpenAI',
      protocol_key: 'openai_responses',
      endpoint_mode: 'follow_default',
      base_url: null,
      default_base_url: 'https://api.openai.com/v1',
      has_api_key: true,
      api_key_masked: 'sk-****1111',
      status: 'active',
    })
    apiMocks.updateChatProviderConfig.mockResolvedValue({
      id: 1,
      scope: 'personal',
      editable: true,
      name: '我的 OpenAI',
      provider_key: 'openai',
      provider_name: 'OpenAI',
      protocol_key: 'openai_responses',
      endpoint_mode: 'fixed',
      base_url: 'https://proxy.example.com/v1',
      default_base_url: 'https://api.openai.com/v1',
      has_api_key: true,
      api_key_masked: 'sk-****8888',
      status: 'active',
    })

    renderPanel('personal')
    await waitFor(() => expect(screen.getByText('我的 OpenAI')).toBeTruthy())
    expect(screen.getByText('https://api.openai.com/v1')).toBeTruthy()
    expect(screen.queryByText('自定义地址')).toBeNull()

    // 1. 向导默认跟随目录默认，不传递 base_url
    await fireEvent.click(screen.getByRole('button', { name: '添加连接' }))
    await waitFor(() => expect(screen.getByRole('heading', { name: '添加模型连接' })).toBeTruthy())
    expect(screen.getByText('当前目录默认地址')).toBeTruthy()
    await fireEvent.click(screen.getByRole('button', { name: '创建连接' }))
    await waitFor(() => {
      expect(apiMocks.createChatProviderConfig).toHaveBeenCalledWith(
        expect.objectContaining({
          catalog_provider_key: 'openai',
          endpoint_mode: 'follow_default',
          base_url: null,
        }),
      )
    })
    await waitFor(() => expect(screen.queryByRole('heading', { name: '添加模型连接' })).toBeNull())

    // 2. 向导切换到使用固定地址，要求填写并传递自定义 base_url
    apiMocks.createChatProviderConfig.mockClear()
    await fireEvent.click(screen.getByRole('button', { name: '添加连接' }))
    await waitFor(() => expect(screen.getByRole('heading', { name: '添加模型连接' })).toBeTruthy())
    await fireEvent.click(screen.getByRole('radio', { name: '使用固定地址' }))
    await fireEvent.click(screen.getByRole('button', { name: '创建连接' }))
    expect(screen.getByText('使用固定地址模式时必须填写 Base URL')).toBeTruthy()
    await fireEvent.update(screen.getByLabelText(/固定 Base URL/), 'https://custom-gateway.test/v1')
    await fireEvent.click(screen.getByRole('button', { name: '创建连接' }))
    await waitFor(() => {
      expect(apiMocks.createChatProviderConfig).toHaveBeenCalledWith(
        expect.objectContaining({
          endpoint_mode: 'fixed',
          base_url: 'https://custom-gateway.test/v1',
        }),
      )
    })
    await waitFor(() => expect(screen.queryByRole('heading', { name: '添加模型连接' })).toBeNull())

    // 3. 编辑现有连接切至固定地址
    const card = screen.getByText('我的 OpenAI').closest('article')!
    await fireEvent.click(within(card).getAllByRole('button', { name: '编辑' })[0]!)
    await waitFor(() => expect(screen.getByRole('heading', { name: /编辑连接/ })).toBeTruthy())
    await fireEvent.click(screen.getByRole('radio', { name: '使用固定地址' }))
    await fireEvent.update(screen.getByLabelText(/固定 Base URL/), 'https://proxy.example.com/v1')
    await fireEvent.click(screen.getByRole('button', { name: '保存连接' }))
    await waitFor(() => {
      expect(apiMocks.updateChatProviderConfig).toHaveBeenCalledWith(
        1,
        expect.objectContaining({
          endpoint_mode: 'fixed',
          base_url: 'https://proxy.example.com/v1',
        }),
      )
    })
  })
})
