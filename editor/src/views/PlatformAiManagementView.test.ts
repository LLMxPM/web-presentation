/**
 * 文件功能：验证平台全局 AI 管理页面（PlatformAiManagementView）的运行策略、目录同步与全局模型连接池。
 */
import { fireEvent, render, screen, waitFor, within } from '@testing-library/vue'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'

import PlatformAiManagementView from '@/views/PlatformAiManagementView.vue'
import { ADMIN_SETTINGS_QUERY_KEY } from '@/api/adminSettings'
import { Message } from '@/utils/message'

const adminSettingsMocks = vi.hoisted(() => ({
  fetchAdminSettings: vi.fn(),
  updateAdminSettings: vi.fn(),
}))

const modelConfigMocks = vi.hoisted(() => ({
  getModelCatalogSyncState: vi.fn(),
  refreshModelCatalog: vi.fn(),
  listChatProviderCatalog: vi.fn(),
  listChatModelCatalog: vi.fn(),
  listImageProviderCatalog: vi.fn(),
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
  push: vi.fn(),
}))

vi.mock('@/api/adminSettings', async importOriginal => ({
  ...await importOriginal<typeof import('@/api/adminSettings')>(),
  fetchAdminSettings: adminSettingsMocks.fetchAdminSettings,
  updateAdminSettings: adminSettingsMocks.updateAdminSettings,
}))

vi.mock('@/api/model-config', () => modelConfigMocks)

vi.mock('vue-router', () => ({
  useRouter: () => ({ push: modelConfigMocks.push }),
  useRoute: () => ({ query: { returnTo: '/workspaces/1/home' } }),
}))

vi.mock('@/utils/message', () => ({
  Message: { error: vi.fn(), success: vi.fn() },
  createConfirm: vi.fn(() => Promise.resolve(true)),
}))

const customUiTabs = {
  name: 'UiTabs',
  props: ['modelValue', 'items'],
  emits: ['update:modelValue'],
  template: `
    <div class="tabs-stub">
      <div class="tab-triggers">
        <button
          v-for="item in items"
          :key="item.value"
          @click="$emit('update:modelValue', item.value)"
        >
          {{ item.label }}
        </button>
      </div>
      <div class="tab-contents">
        <div v-for="item in items" :key="item.value">
          <slot v-if="modelValue === item.value" :name="item.value" />
        </div>
      </div>
    </div>
  `,
}

function createGlobalChatModel(overrides: Record<string, unknown> = {}) {
  return {
    id: 101,
    name: '公共 Claude 3.5 Sonnet',
    model_id: 'claude-3-5-sonnet',
    protocol_key: 'anthropic_chat',
    scope: 'global',
    editable: true,
    provider_config_id: 201,
    provider_name: 'Anthropic',
    provider_key: 'anthropic',
    catalog_version: '2026.10.01',
    capability: {
      supports_tool_call: true,
      supports_image_input: true,
      supports_reasoning: true,
    },
    capability_override: {},
    advanced_config: {},
    effective_budget: {
      budget_policy_version: 'v1',
      context_tokens: 200000,
      input_tokens: 168000,
      output_tokens: 32000,
      request_output_tokens: 32000,
      required_model_context_tokens: 200000,
      compression_trigger_tokens: 100000,
      compression_target_tokens: 20000,
    },
    reasoning_choices: {
      supported: true,
      modes: ['auto', 'effort'],
      effort_options: ['low', 'high'],
      budget_min: null,
      budget_max: null,
      supports_explicit_disable: false,
    },
    status: 'active',
    ...overrides,
  }
}

describe('PlatformAiManagementView', () => {
  let queryClient: QueryClient

  function renderView() {
    return render(PlatformAiManagementView, {
      global: {
        plugins: [[VueQueryPlugin, { queryClient }]],
        stubs: {
          teleport: true,
          UiTabs: customUiTabs,
          UiSelect: {
            props: ['modelValue', 'options', 'disabled'],
            emits: ['update:modelValue'],
            template: `<select :value="modelValue" :disabled="disabled" @change="$emit('update:modelValue', typeof modelValue === 'number' ? Number($event.target.value) : $event.target.value)"><option v-for="item in options" :key="item.value" :value="item.value">{{ item.label }}</option></select>`,
          },
          UiCombobox: {
            props: ['modelValue', 'options', 'placeholder', 'id'],
            emits: ['update:modelValue'],
            template: `<select :id="id" :aria-label="placeholder || '选择模型'" :value="modelValue ?? ''" @change="$emit('update:modelValue', $event.target.value ? (/^\\d+$/.test($event.target.value) ? Number($event.target.value) : $event.target.value) : null)"><option value="">{{ placeholder || '选择模型' }}</option><option v-for="item in options" :key="String(item.value)" :value="item.value">{{ item.label }}</option></select>`,
          },
        },
      },
    })
  }

  beforeEach(() => {
    vi.clearAllMocks()
    queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
    })

    adminSettingsMocks.fetchAdminSettings.mockResolvedValue({
      categories: ['ai'],
      safe_mode_warnings: [],
      items: [
        {
          key: 'ai_enabled',
          category: 'ai',
          description: '平台 AI 总开关',
          value_type: 'bool',
          value: true,
          default_value: true,
          is_secret: false,
          editable: true,
          is_env_overridden: false,
        },
        {
          key: 'ai_model_catalog_sync_enabled',
          category: 'ai',
          description: '模型目录自动同步',
          value_type: 'bool',
          value: true,
          default_value: true,
          is_secret: false,
          editable: true,
          is_env_overridden: false,
        },
        {
          key: 'ai_image_transport_mode',
          category: 'ai',
          description: '图片传输模式',
          value_type: 'str',
          value: 'auto',
          default_value: 'auto',
          is_secret: false,
          editable: true,
          is_env_overridden: false,
        },
        {
          key: 'ai_agent_stream_idle_timeout_seconds',
          category: 'ai',
          description: '流式超时',
          value_type: 'float',
          value: 60,
          default_value: 60,
          is_secret: false,
          editable: true,
          is_env_overridden: false,
        },
        {
          key: 'ai_llm_http_trace_enabled',
          category: 'ai',
          description: 'HTTP 追踪',
          value_type: 'bool',
          value: false,
          default_value: false,
          is_secret: false,
          editable: true,
          is_env_overridden: false,
        },
      ],
    })

    modelConfigMocks.getModelCatalogSyncState.mockResolvedValue({
      catalog_version: '2026.10.01',
      last_attempt_at: '2026-10-02T10:00:00Z',
      last_success_at: '2026-10-02T10:00:00Z',
      last_error: null,
      syncing: false,
    })
    modelConfigMocks.listChatProviderCatalog.mockResolvedValue([
      {
        provider_key: 'anthropic',
        name: 'Anthropic',
        protocol_key: 'anthropic_chat',
        default_base_url: 'https://api.anthropic.com',
        catalog_version: '2026.10.01',
      },
    ])
    modelConfigMocks.listChatModelCatalog.mockResolvedValue([
      {
        provider_key: 'anthropic',
        model_id: 'claude-3-5-sonnet',
        name: 'Claude 3.5 Sonnet',
        protocol_key: 'anthropic_chat',
        supports_tool_call: true,
        input_modalities: ['text', 'image'],
      },
    ])
    modelConfigMocks.listImageProviderCatalog.mockResolvedValue([])
    modelConfigMocks.listChatModelConfigs.mockResolvedValue([
      createGlobalChatModel({ id: 101, name: '公共 Claude 3.5 Sonnet', scope: 'global' }),
      createGlobalChatModel({ id: 102, name: '个人私有模型', model_id: 'gpt-4o', scope: 'personal' }),
    ])
    modelConfigMocks.listChatProviderConfigs.mockResolvedValue([
      {
        id: 201,
        name: '官方 Anthropic',
        provider_key: 'anthropic',
        provider_name: 'Anthropic',
        protocol_key: 'anthropic_chat',
        scope: 'global',
        status: 'active',
        has_api_key: true,
        api_key_masked: 'sk-****',
        editable: true,
      },
      {
        id: 202,
        name: '个人连接',
        provider_key: 'anthropic',
        provider_name: 'Anthropic',
        protocol_key: 'anthropic_chat',
        scope: 'personal',
        status: 'active',
        has_api_key: true,
        editable: true,
      },
    ])
    modelConfigMocks.listImageProviderConfigs.mockResolvedValue([])
    modelConfigMocks.listImageModelConfigs.mockResolvedValue([])
    modelConfigMocks.getChatModelBinding.mockImplementation(async (slot: string) => (
      slot === 'agent_coordinator'
        ? {
            slot: 'agent_coordinator',
            slot_label: '内容助手',
            model_config_id: 101,
            model_name: '公共 Claude 3.5 Sonnet',
            provider_config_id: 201,
            provider_config_name: '官方 Anthropic',
            provider_key: 'anthropic',
            provider_name: 'Anthropic',
            model_id: 'claude-3-5-sonnet',
            binding_ready: true,
            inherited_from_global: false,
          }
        : {
            slot,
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
  })

  it('保存策略时排除 ENV 锁定字段并更新管理中心共享快照', async () => {
    const settings = await adminSettingsMocks.fetchAdminSettings()
    settings.items[0].is_env_overridden = true
    settings.safe_mode_warnings = [{ key: 'ai_llm_http_trace_enabled', error: '非法值', fallback_value: false }]
    adminSettingsMocks.fetchAdminSettings.mockResolvedValue(settings)
    adminSettingsMocks.updateAdminSettings.mockResolvedValue({ ...settings, safe_mode_warnings: [] })
    renderView()
    await waitFor(() => expect(queryClient.getQueryData(ADMIN_SETTINGS_QUERY_KEY)).toBeDefined())
    expect(screen.getByRole('checkbox', { name: '平台 AI 总开关' })).toBeDisabled()
    await fireEvent.click(screen.getByRole('checkbox', { name: 'LLM HTTP 协议网络跟踪' }))
    adminSettingsMocks.fetchAdminSettings.mockResolvedValue({ ...settings, safe_mode_warnings: [] })
    await fireEvent.click(screen.getByRole('button', { name: '保存策略' }))
    await waitFor(() => expect(adminSettingsMocks.updateAdminSettings).toHaveBeenCalled())
    expect(adminSettingsMocks.updateAdminSettings.mock.calls[0][0]).not.toHaveProperty('ai_enabled')
    expect(adminSettingsMocks.updateAdminSettings.mock.calls[0][0]).toHaveProperty('ai_llm_http_trace_enabled', true)
    await waitFor(() => expect(queryClient.getQueryData(ADMIN_SETTINGS_QUERY_KEY)).toMatchObject({ safe_mode_warnings: [] }))
  })

  it('加载失败后保持只读，不能把前端默认值覆盖到服务端', async () => {
    adminSettingsMocks.fetchAdminSettings.mockRejectedValue(new Error('加载失败'))
    renderView()
    await waitFor(() => expect(Message.error).toHaveBeenCalled())
    expect(screen.getByRole('button', { name: '保存策略' })).toBeDisabled()
    expect(screen.getByRole('checkbox', { name: '平台 AI 总开关' })).toBeDisabled()
    expect(adminSettingsMocks.updateAdminSettings).not.toHaveBeenCalled()
  })

  it('切换到模型规格目录 Tab 时展示缓存版本并支持点击同步', async () => {
    modelConfigMocks.refreshModelCatalog.mockResolvedValue({
      catalog_version: '2026.10.02',
      last_attempt_at: '2026-10-02T12:00:00Z',
      last_success_at: '2026-10-02T12:00:00Z',
      last_error: null,
      syncing: false,
    })

    renderView()
    await waitFor(() => {
      expect(screen.getByText('Models.dev 规格目录')).toBeTruthy()
    })
    await fireEvent.click(screen.getByText('Models.dev 规格目录'))
    await waitFor(() => {
      expect(screen.getByText('Models.dev 模型目录管理')).toBeTruthy()
      expect(screen.getByText(/2026\.10\.01/)).toBeTruthy()
    })
    await fireEvent.click(screen.getByText('立即同步目录'))
    await waitFor(() => {
      expect(modelConfigMocks.refreshModelCatalog).toHaveBeenCalled()
    })
  })

  it('切换到全局模型池 Tab 时仅列出 global 作用域连接与模型', async () => {
    renderView()
    await fireEvent.click(screen.getByText('全局公共模型池'))

    await waitFor(() => {
      expect(screen.getByText('平台全局默认用途')).toBeTruthy()
      expect(screen.getByText('全局连接与模型')).toBeTruthy()
      expect(screen.getByText('官方 Anthropic')).toBeTruthy()
      expect(screen.getAllByText('公共 Claude 3.5 Sonnet').length).toBeGreaterThan(0)
      expect(screen.queryByText('个人连接')).toBeNull()
      expect(screen.queryByText('个人私有模型')).toBeNull()
    })
    expect(modelConfigMocks.getChatModelBinding).toHaveBeenCalledWith('agent_coordinator', 'global')
  })

  it('在全局模型池支持向导创建 global 连接与模型并强制传递 scope: global', async () => {
    modelConfigMocks.createChatProviderConfig.mockResolvedValue({
      id: 301,
      name: '全新全局 Anthropic',
      provider_key: 'anthropic',
      provider_name: 'Anthropic',
      protocol_key: 'anthropic_chat',
      scope: 'global',
      status: 'active',
      has_api_key: true,
      editable: true,
    })

    renderView()
    await fireEvent.click(screen.getByText('全局公共模型池'))
    await waitFor(() => expect(screen.getByText('官方 Anthropic')).toBeTruthy())

    await fireEvent.click(screen.getByRole('button', { name: '添加连接' }))
    await waitFor(() => expect(screen.getByRole('heading', { name: '添加模型连接' })).toBeTruthy())

    const nameInput = screen.getByLabelText(/连接名称/)
    await fireEvent.update(nameInput, '全新全局 Anthropic')
    await fireEvent.click(screen.getByRole('button', { name: '创建连接' }))

    await waitFor(() => {
      expect(modelConfigMocks.createChatProviderConfig).toHaveBeenCalledWith(
        expect.objectContaining({
          name: '全新全局 Anthropic',
          scope: 'global',
          catalog_provider_key: 'anthropic',
        }),
      )
      expect(screen.queryByRole('heading', { name: '添加模型连接' })).toBeNull()
    })
  })

  it('在全局模型池支持新建、编辑全局模型并强制提交 global 作用域', async () => {
    modelConfigMocks.createChatModelConfig.mockResolvedValue(createGlobalChatModel({ id: 401, name: '全新全局 Claude' }))
    modelConfigMocks.updateChatModelConfig.mockResolvedValue(createGlobalChatModel({ id: 101, status: 'archived' }))

    renderView()
    await fireEvent.click(screen.getByText('全局公共模型池'))
    await waitFor(() => expect(screen.getByText('claude-3-5-sonnet')).toBeTruthy())

    await fireEvent.click(screen.getByRole('button', { name: '添加模型' }))
    await waitFor(() => expect(screen.getByRole('heading', { name: '新建全局模型' })).toBeTruthy())

    await fireEvent.update(screen.getByLabelText(/^模型名称/), '全新全局 Claude')
    const modelSelect = screen.getByLabelText('搜索或选择模型 ID')
    await fireEvent.update(modelSelect, 'claude-3-5-sonnet')
    await fireEvent.click(screen.getByRole('button', { name: '创建模型' }))

    await waitFor(() => {
      expect(modelConfigMocks.createChatModelConfig).toHaveBeenCalledWith(
        expect.objectContaining({
          name: '全新全局 Claude',
          scope: 'global',
          provider_config_id: 201,
          model_id: 'claude-3-5-sonnet',
        }),
      )
      expect(screen.queryByRole('heading', { name: '新建全局模型' })).toBeNull()
    })

    const modelRow = screen.getByText('claude-3-5-sonnet').closest('tr')!
    await fireEvent.click(within(modelRow).getByRole('button', { name: '编辑' }))
    expect(screen.getByRole('heading', { name: '编辑全局模型' })).toBeTruthy()
    await fireEvent.click(screen.getByRole('button', { name: '取消' }))
    expect(screen.queryByRole('heading', { name: '编辑全局模型' })).toBeNull()
  })
})
