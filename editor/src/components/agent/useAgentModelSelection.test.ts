/**
 * 文件功能：验证内容助手模型与推理强度选择逻辑（仅在支持显式关闭时开放“关闭推理”并在换模型后重置）。
 */
import { computed, defineComponent, ref } from 'vue'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { render, waitFor } from '@testing-library/vue'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { useAgentModelSelection } from '@/components/agent/useAgentModelSelection'

const apiMocks = vi.hoisted(() => ({
  listChatModelConfigs: vi.fn(),
  getChatModelBinding: vi.fn(),
}))

vi.mock('@/api/model-config', () => apiMocks)

function makeModelConfig(overrides: {
  id: number
  name: string
  protocol_key: string
  supports_explicit_disable: boolean
  effort_options?: string[]
}) {
  return {
    id: overrides.id,
    scope: 'personal',
    editable: true,
    name: overrides.name,
    provider_config_id: 1,
    provider_name: 'Provider',
    provider_key: 'provider',
    protocol_key: overrides.protocol_key,
    model_id: overrides.name,
    capability: { supports_tool_call: true, supports_image_input: false, supports_reasoning: true },
    capability_override: {},
    advanced_config: {},
    effective_budget: {
      budget_policy_version: 'v1',
      context_tokens: 128000,
      input_tokens: 96000,
      output_tokens: 32000,
      request_output_tokens: 32000,
      required_model_context_tokens: 128000,
      compression_trigger_tokens: 64000,
      compression_target_tokens: 12800,
    },
    reasoning_choices: {
      supported: true,
      modes: overrides.supports_explicit_disable ? ['auto', 'disabled', 'effort'] : ['auto', 'effort'],
      effort_options: overrides.effort_options ?? ['low', 'high'],
      budget_min: null,
      budget_max: null,
      supports_explicit_disable: overrides.supports_explicit_disable,
    },
    status: 'active',
  }
}

function setupComposable() {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  })
  let state!: ReturnType<typeof useAgentModelSelection>
  const Harness = defineComponent({
    setup() {
      state = useAgentModelSelection({
        activeSessionId: ref(''),
        activeSession: computed(() => null),
        activeRun: computed(() => null),
        selectedAgent: computed(() => null),
        agentId: computed(() => 'agent-coordinator'),
      })
      return () => null
    },
  })
  render(Harness, {
    global: { plugins: [[VueQueryPlugin, { queryClient }]] },
  })
  return state
}

describe('useAgentModelSelection', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    apiMocks.getChatModelBinding.mockResolvedValue({
      slot: 'agent_coordinator',
      slot_label: '内容助手',
      model_config_id: 101,
      binding_ready: true,
      inherited_from_global: false,
    })
    apiMocks.listChatModelConfigs.mockResolvedValue([
      makeModelConfig({
        id: 101,
        name: 'ToggleCapableModel',
        protocol_key: 'openrouter_chat',
        supports_explicit_disable: true,
        effort_options: ['low', 'high'],
      }),
      makeModelConfig({
        id: 102,
        name: 'EffortOnlyModel',
        protocol_key: 'openai_responses',
        supports_explicit_disable: false,
        effort_options: ['low', 'high'],
      }),
    ])
  })

  it('仅在 supports_explicit_disable 为真时展示关闭推理，并在切换到不支持模型后重置为自动', async () => {
    const selection = setupComposable()
    await waitFor(() => expect(selection.selectedRunLlmConfig.value?.id).toBe(101))

    expect(selection.runReasoningDropdownItems.value.map(item => item.value)).toEqual([
      'auto',
      'disabled',
      'effort:low',
      'effort:high',
    ])

    selection.handleRunReasoningSelect('disabled')
    expect(selection.selectedRunReasoning.value).toEqual({ mode: 'disabled', value: null })
    expect(selection.reasoningPolicyLabel.value).toBe('关闭推理')

    selection.handleLlmModelSelect('102')
    await waitFor(() => expect(selection.selectedRunLlmConfig.value?.id).toBe(102))

    expect(selection.selectedRunReasoning.value).toEqual({ mode: 'auto' })
    expect(selection.runReasoningDropdownItems.value.map(item => item.value)).toEqual([
      'auto',
      'effort:low',
      'effort:high',
    ])
    selection.handleRunReasoningSelect('disabled')
    expect(selection.selectedRunReasoning.value).toEqual({ mode: 'auto', value: null })
  })
})
