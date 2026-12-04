/**
 * 文件功能：验证个人设置拆分后的四个一级视图（模型连接、助手提示词、代码规范、工具配置）的渲染与交互。
 */
import { fireEvent, render, screen, waitFor, within } from '@testing-library/vue'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { createPinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import AccountAiModelsView from '@/views/AccountAiModelsView.vue'
import AccountAiPromptView from '@/views/AccountAiPromptView.vue'
import AccountAiCodeStandardsView from '@/views/AccountAiCodeStandardsView.vue'
import AccountAiToolsView from '@/views/AccountAiToolsView.vue'

const modelConfigMocks = vi.hoisted(() => ({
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

const listAgentConfigsMock = vi.fn()
const listAgentCodeStandardsMock = vi.fn()
const updateAgentConfigMock = vi.fn()
const updateAgentCodeStandardMock = vi.fn()
const updateAgentToolConfigMock = vi.fn()
const messageSuccessMock = vi.fn()
const messageErrorMock = vi.fn()
const createConfirmMock = vi.fn()
const routerReplaceMock = vi.fn()
const routeQuery: Record<string, string> = {}

vi.mock('vue-router', () => ({
  useRoute: () => ({ query: routeQuery }),
  useRouter: () => ({ replace: (...args: unknown[]) => routerReplaceMock(...args) }),
  onBeforeRouteLeave: vi.fn(),
}))

vi.mock('@/api/model-config', () => modelConfigMocks)

vi.mock('@/api/agent-config', () => ({
  listAgentConfigs: () => listAgentConfigsMock(),
  listAgentCodeStandards: (...args: unknown[]) => listAgentCodeStandardsMock(...args),
  updateAgentConfig: (...args: unknown[]) => updateAgentConfigMock(...args),
  updateAgentCodeStandard: (...args: unknown[]) => updateAgentCodeStandardMock(...args),
  updateAgentToolConfig: (...args: unknown[]) => updateAgentToolConfigMock(...args),
}))

vi.mock('@/utils/message', () => ({
  Message: {
    success: (...args: unknown[]) => messageSuccessMock(...args),
    error: (...args: unknown[]) => messageErrorMock(...args),
  },
  createConfirm: (...args: unknown[]) => createConfirmMock(...args),
}))

function createAgentConfig() {
  return {
    id: 'agent-coordinator',
    name: '内容助手',
    llm_slot: 'agent_coordinator',
    system_prompt: '系统默认提示词',
    effective_prompt: '系统默认提示词',
    prompt_customized: false,
    tool_groups: [
      {
        key: 'page_write',
        label: '页面写入',
        tools: [
          {
            key: 'apply_page_edits',
            label: '应用页面 Edits',
            group_key: 'page_write',
            group_label: '页面写入',
            default_description: '应用页面 Edits 说明。',
            description_override: null,
            instructions_override: null,
            enabled: true,
            configurable: true,
            requires_confirmation: true,
            risk_level: 'danger',
            agent_guide: {
              effective_description: '应用页面 Edits 生效说明',
              system_description: '应用页面 Edits 系统说明',
              required_context_fields: [],
              runtime_disclosure_groups: [],
              instructions: null,
              parameters_schema: {},
              call_example: {},
              response_example: null,
              response_notes: null,
            },
          },
        ],
      },
    ],
  }
}

function createTestingRenderOptions() {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  })
  return {
    global: {
      plugins: [
        [VueQueryPlugin, { queryClient }] as [typeof VueQueryPlugin, { queryClient: QueryClient }],
        createPinia(),
      ],
      stubs: {
        teleport: true,
        UiSelect: {
          props: ['modelValue', 'options'],
          emits: ['update:modelValue'],
          template: `<select :value="modelValue" @change="$emit('update:modelValue', $event.target.value)"><option v-for="option in options" :key="String(option.value)" :value="option.value">{{ option.label }}</option></select>`,
        },
        UiCombobox: {
          props: ['modelValue', 'options', 'placeholder'],
          emits: ['update:modelValue'],
          template: `<select :aria-label="placeholder || '选择模型'" :value="modelValue ?? ''" @change="$emit('update:modelValue', $event.target.value || null)"><option value="">{{ placeholder || '选择模型' }}</option><option v-for="option in options" :key="String(option.value)" :value="option.value">{{ option.label }}</option></select>`,
        },
      },
    },
  }
}

describe('个人设置拆分后一级视图测试', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    for (const key of Object.keys(routeQuery)) delete routeQuery[key]
    listAgentConfigsMock.mockResolvedValue([createAgentConfig()])
    modelConfigMocks.listChatProviderCatalog.mockResolvedValue([
      {
        provider_key: 'deepseek',
        name: 'DeepSeek',
        protocol_key: 'openai_compatible_chat',
        catalog_version: '2026.10.01',
      },
    ])
    modelConfigMocks.listChatModelCatalog.mockResolvedValue([
      {
        provider_key: 'deepseek',
        model_id: 'deepseek-chat',
        name: 'DeepSeek Chat',
        protocol_key: 'openai_compatible_chat',
        context_tokens: 64000,
        input_modalities: ['text'],
        output_modalities: ['text'],
        supports_tool_call: true,
      },
    ])
    modelConfigMocks.listImageProviderCatalog.mockResolvedValue([])
    modelConfigMocks.getModelCatalogSyncState.mockResolvedValue({
      catalog_version: '2026.10.01',
      last_attempt_at: null,
      last_success_at: null,
      last_error: null,
      syncing: false,
    })
    modelConfigMocks.listChatProviderConfigs.mockResolvedValue([
      {
        id: 1,
        scope: 'personal',
        editable: true,
        name: 'DeepSeek 官方',
        provider_key: 'deepseek',
        provider_name: 'DeepSeek',
        protocol_key: 'openai_compatible_chat',
        base_url: null,
        has_api_key: true,
        api_key_masked: 'sk-****1234',
        status: 'active',
        updated_at: '2026-04-18T10:00:00+08:00',
      },
    ])
    modelConfigMocks.listImageProviderConfigs.mockResolvedValue([])
    modelConfigMocks.listChatModelConfigs.mockResolvedValue([
      {
        id: 10,
        scope: 'personal',
        editable: true,
        name: 'DeepSeek V3',
        provider_config_id: 1,
        provider_name: 'DeepSeek',
        provider_key: 'deepseek',
        protocol_key: 'openai_compatible_chat',
        model_id: 'deepseek-chat',
        catalog_version: '2026.10.01',
        capability: { supports_tool_call: true, supports_image_input: false },
        capability_override: {},
        advanced_config: {},
        effective_budget: {
          budget_policy_version: 'v1',
          context_tokens: 64000,
          input_tokens: 48000,
          output_tokens: 16000,
          request_output_tokens: 16000,
          required_model_context_tokens: 64000,
          compression_trigger_tokens: 32000,
          compression_target_tokens: 8000,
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
    modelConfigMocks.listImageModelConfigs.mockResolvedValue([])
    modelConfigMocks.getChatModelBinding.mockImplementation(async (slot: string) => (
      slot === 'agent_coordinator'
        ? {
            slot: 'agent_coordinator',
            slot_label: '内容助手',
            model_config_id: 10,
            model_name: 'DeepSeek V3',
            provider_config_id: 1,
            provider_config_name: 'DeepSeek 官方',
            provider_key: 'deepseek',
            provider_name: 'DeepSeek',
            model_id: 'deepseek-chat',
            binding_ready: true,
            inherited_from_global: false,
          }
        : {
            slot: 'image_understanding',
            slot_label: '图片理解',
            model_config_id: null,
            binding_ready: false,
            inherited_from_global: false,
          }
    ))
    modelConfigMocks.getImageModelBinding.mockResolvedValue({
      slot: 'image_generation',
      slot_label: '图片生成',
      model_config_id: null,
      binding_ready: false,
      inherited_from_global: false,
    })
    listAgentCodeStandardsMock.mockResolvedValue([
      {
        standard_type: 'page',
        content: '页面规范内容',
        default_content: '页面默认规范',
        customized: false,
      },
      {
        standard_type: 'component',
        content: '组件规范内容',
        default_content: '组件默认规范',
        customized: false,
      },
    ])
  })

  it('AccountAiModelsView 应同页渲染核心能力用途与连接树列表并支持类型筛选', async () => {
    render(AccountAiModelsView, createTestingRenderOptions())

    await waitFor(() => {
      expect(screen.getAllByText('模型连接').length).toBeGreaterThan(0)
      expect(screen.getByText('核心能力用途')).toBeTruthy()
      expect(screen.getByText('连接与模型')).toBeTruthy()
      expect(screen.getByText('DeepSeek 官方')).toBeTruthy()
      expect(screen.getAllByText('DeepSeek V3').length).toBeGreaterThan(0)
      expect(screen.getByText('deepseek-chat')).toBeTruthy()
    })

    const domainSelect = (Array.from(document.querySelectorAll('select')) as HTMLSelectElement[])
      .find(el => Array.from(el.options).some(option => option.textContent === '全部类型'))
    expect(domainSelect).toBeTruthy()
    await fireEvent.update(domainSelect!, 'image')
    await waitFor(() => {
      expect(screen.getByText('没有匹配的连接或模型，请调整搜索条件。')).toBeTruthy()
    })

    await fireEvent.update(domainSelect!, 'chat')
    await waitFor(() => {
      expect(screen.getByText('DeepSeek 官方')).toBeTruthy()
      expect(screen.getByText('deepseek-chat')).toBeTruthy()
    })
  })

  it('AccountAiModelsView 编辑模型时支持状态设置并直接关闭弹窗（消除两层弹窗）', async () => {
    modelConfigMocks.updateChatModelConfig.mockResolvedValue({
      id: 10,
      scope: 'personal',
      editable: true,
      name: 'DeepSeek V3',
      model_id: 'deepseek-chat',
      provider_config_id: 1,
      status: 'archived',
    })

    render(AccountAiModelsView, createTestingRenderOptions())
    await waitFor(() => {
      expect(screen.getByText('deepseek-chat')).toBeTruthy()
    })

    const modelRow = screen.getByText('deepseek-chat').closest('tr')!
    await fireEvent.click(within(modelRow).getByRole('button', { name: '编辑' }))
    await waitFor(() => {
      expect(screen.getByRole('heading', { name: '编辑模型' })).toBeTruthy()
    })

    const statusSelect = (Array.from(document.querySelectorAll('select')) as HTMLSelectElement[])
      .find(el => Array.from(el.options).some(option => option.textContent?.includes('启用 (Active)')))
    expect(statusSelect).toBeTruthy()
    await fireEvent.update(statusSelect!, 'archived')

    await fireEvent.click(screen.getByRole('button', { name: '保存模型' }))
    await waitFor(() => {
      expect(modelConfigMocks.updateChatModelConfig).toHaveBeenCalledWith(
        10,
        expect.objectContaining({
          status: 'archived',
        }),
      )
      expect(screen.queryByRole('heading', { name: '编辑模型' })).toBeNull()
    })
  })

  it('AccountAiPromptView 应展示系统提示词编辑器与保存交互', async () => {
    render(AccountAiPromptView, createTestingRenderOptions())

    await waitFor(() => {
      expect(screen.getAllByText('助手提示词').length).toBeGreaterThan(0)
      expect(screen.getByText('系统默认')).toBeTruthy()
      const textarea = screen.getByLabelText('完整提示词内容') as HTMLTextAreaElement
      expect(textarea.value).toBe('系统默认提示词')
    })

    const textarea = screen.getByLabelText('完整提示词内容') as HTMLTextAreaElement
    await fireEvent.update(textarea, '新修改的提示词内容')
    expect(screen.getByText('提示词修改尚未保存，离开前请先保存。')).toBeTruthy()

    await fireEvent.click(screen.getByRole('button', { name: '保存提示词' }))

    expect(updateAgentConfigMock).toHaveBeenCalledWith('agent-coordinator', {
      prompt_override: '新修改的提示词内容',
    })
  })

  it('AccountAiCodeStandardsView 应展示代码规范编辑与切换', async () => {
    render(AccountAiCodeStandardsView, createTestingRenderOptions())

    await waitFor(() => {
      expect(screen.getAllByText('代码规范').length).toBeGreaterThan(0)
      expect(screen.getAllByText('页面代码规范').length).toBeGreaterThan(0)
      expect(screen.getAllByText('组件代码规范').length).toBeGreaterThan(0)
      const textarea = screen.getByLabelText('代码规范内容') as HTMLTextAreaElement
      expect(textarea.value).toBe('页面规范内容')
    })
  })

  it('AccountAiToolsView 应展示工具列表与搜索筛选', async () => {
    render(AccountAiToolsView, createTestingRenderOptions())

    await waitFor(() => {
      expect(screen.getAllByText('工具配置').length).toBeGreaterThan(0)
    })
    await waitFor(() => {
      expect(screen.getByText('应用页面 Edits')).toBeTruthy()
    })
    expect(screen.getAllByText('页面写入').length).toBeGreaterThan(0)
  })
})
