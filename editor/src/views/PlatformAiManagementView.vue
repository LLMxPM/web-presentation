<!-- 文件功能：平台全局 AI 管理视图，维护平台级 AI 运行策略、Models.dev 规格目录同步及全局模型连接池。 -->
<template>
  <div class="platform-ai-management space-y-6 pb-16">
    <SettingsPageHeader
      title="平台 AI 管理"
      description="统一维护平台级公共模型连接、默认用途与运行时策略。"
      badge="平台管理员"
      badge-tone="accent"
    >
      <template #actions>
        <UiButton variant="secondary" size="sm" :disabled="loading || saving" @click="handleRefreshAll">
          <RotateCw class="h-3.5 w-3.5" :class="{ 'animate-spin': loading }" />
          <span>刷新</span>
        </UiButton>
        <UiButton variant="primary" size="sm" :loading="saving" :disabled="loading || !isDirty" @click="handleSaveSettings">
          <Save class="h-3.5 w-3.5" />
          <span>保存策略</span>
        </UiButton>
      </template>
    </SettingsPageHeader>

    <UiTabs v-model="activeTab" :items="tabItems" content-class="pt-6">
      <!-- 运行策略与技术参数 -->
      <template #runtime>
        <div class="space-y-6">
          <div class="rounded-ui-xl border border-border bg-surface p-6 shadow-xs space-y-6">
            <div class="border-b border-border-muted pb-4">
              <h2 class="text-base font-semibold text-text">平台 AI 运行策略</h2>
              <p class="mt-1 text-xs text-text-muted">控制平台 AI 服务可用性与流式推理容错参数。</p>
            </div>

            <div class="space-y-5 max-w-2xl">
              <div class="flex items-center justify-between rounded-ui-lg border border-border-muted p-4 bg-surface-muted/30">
                <div>
                  <div class="text-sm font-semibold text-text">平台 AI 总开关</div>
                  <div class="text-xs text-text-muted">关闭后全平台禁用 AI 创作者助手与自动化任务生成</div>
                </div>
                <UiCheckbox
                  aria-label="平台 AI 总开关"
                  v-model="systemSettingsForm.ai_enabled"
                  :disabled="isKeyDisabled('ai_enabled')"
                />
              </div>

              <UiFormField
                label="AI 图片传输与预览模式"
                v-slot="field"
                description="auto 自动择优，url 使用对象存储直链，base64 内嵌二进制 Base64"
              >
                <div class="flex items-center gap-2">
                  <UiSelect
                    :id="field.inputId"
                    :aria-describedby="field.describedBy"
                    v-model="systemSettingsForm.ai_image_transport_mode"
                    :options="imageTransportOptions"
                    :disabled="isKeyDisabled('ai_image_transport_mode')"
                    class="w-full"
                  />
                  <UiBadge v-if="isKeyEnvOverridden('ai_image_transport_mode')" tone="accent">ENV 覆盖</UiBadge>
                </div>
              </UiFormField>

              <UiFormField
                label="AI 流式生成无响应空闲超时 (秒)"
                v-slot="field"
                description="防止长上下文或复杂推理模型因下游网络挂死持续占用协调器任务租约"
              >
                <div class="flex items-center gap-2">
                  <UiInput
                    :input-id="field.inputId"
                    :described-by="field.describedBy"
                    v-model.number="systemSettingsForm.ai_agent_stream_idle_timeout_seconds"
                    type="number"
                    :disabled="isKeyDisabled('ai_agent_stream_idle_timeout_seconds')"
                  />
                  <UiBadge v-if="isKeyEnvOverridden('ai_agent_stream_idle_timeout_seconds')" tone="accent">ENV 覆盖</UiBadge>
                </div>
              </UiFormField>

              <div class="flex items-center justify-between rounded-ui-lg border border-border-muted p-4 bg-surface-muted/30">
                <div>
                  <div class="text-sm font-semibold text-text">LLM HTTP 协议网络跟踪</div>
                  <div class="text-xs text-text-muted">开启后在服务端日志中记录发往模型供应商的完整 HTTP 请求与响应报文（自动脱敏密钥）</div>
                </div>
                <UiCheckbox
                  aria-label="LLM HTTP 协议网络跟踪"
                  v-model="systemSettingsForm.ai_llm_http_trace_enabled"
                  :disabled="isKeyDisabled('ai_llm_http_trace_enabled')"
                />
              </div>
            </div>
          </div>
        </div>
      </template>

      <!-- Models.dev 目录同步 -->
      <template #catalog>
        <div class="space-y-6">
          <div class="rounded-ui-xl border border-border bg-surface p-6 shadow-xs space-y-6">
            <div class="border-b border-border-muted pb-4 flex flex-wrap items-center justify-between gap-4">
              <div>
                <h2 class="text-base font-semibold text-text">Models.dev 模型目录管理</h2>
                <p class="mt-1 text-xs text-text-muted">
                  统一管理 Models.dev 模型规格白名单缓存。平台通过白名单接入受信供应商协议，不动态引入外部 SDK。
                </p>
              </div>
              <UiButton
                variant="secondary"
                size="sm"
                :loading="syncingCatalog"
                :disabled="loading || saving || syncingCatalog"
                @click="handleSyncCatalog"
              >
                <RotateCw class="h-3.5 w-3.5" :class="{ 'animate-spin': syncingCatalog }" />
                <span>立即同步目录</span>
              </UiButton>
            </div>

            <div class="space-y-4 max-w-2xl">
              <div class="flex items-center justify-between rounded-ui-lg border border-border-muted p-4 bg-surface-muted/30">
                <div>
                  <div class="text-sm font-semibold text-text">模型目录自动定时同步</div>
                  <div class="text-xs text-text-muted">系统后台定期拉取 Models.dev 最新模型能力、上下文窗口与推理选项</div>
                </div>
                <UiCheckbox
                  aria-label="模型目录自动定时同步"
                  v-model="systemSettingsForm.ai_model_catalog_sync_enabled"
                  :disabled="isKeyDisabled('ai_model_catalog_sync_enabled')"
                />
              </div>

              <div class="rounded-ui-lg border border-border p-4 bg-surface-muted/20 space-y-3">
                <div class="text-xs font-semibold text-text-secondary uppercase tracking-wider">目录缓存当前状态</div>
                <div class="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
                  <div>
                    <span class="text-text-muted">当前版本: </span>
                    <span class="font-mono font-medium text-text">{{ catalogSyncState?.catalog_version || '未同步 / 本地内置' }}</span>
                  </div>
                  <div>
                    <span class="text-text-muted">上次同步成功: </span>
                    <span class="font-mono font-medium text-text">{{ formatTimestamp(catalogSyncState?.last_success_at) }}</span>
                  </div>
                  <div v-if="catalogSyncState?.last_attempt_at">
                    <span class="text-text-muted">上次尝试时间: </span>
                    <span class="font-mono text-text-secondary">{{ formatTimestamp(catalogSyncState?.last_attempt_at) }}</span>
                  </div>
                  <div v-if="catalogSyncState?.last_error" class="sm:col-span-2 text-danger font-medium">
                    同步异常: {{ catalogSyncState.last_error }}
                  </div>
                </div>
              </div>
            </div>
          </div>
        </div>
      </template>

      <!-- 全局公共模型池 -->
      <template #global-pool>
        <AiModelWorkspacePanel ref="workspaceRef" scope="global" />
      </template>
    </UiTabs>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { useQueryClient } from '@tanstack/vue-query'
import { RotateCw, Save } from '@lucide/vue'

import { ADMIN_SETTINGS_QUERY_KEY, fetchAdminSettings, updateAdminSettings } from '@/api/adminSettings'
import { getErrorMessage } from '@/api/http'
import {
  getModelCatalogSyncState,
  refreshModelCatalog,
  type ModelCatalogSyncItem,
} from '@/api/model-config'
import AiModelWorkspacePanel from '@/components/account-ai/AiModelWorkspacePanel.vue'
import SettingsPageHeader from '@/components/layout/SettingsPageHeader.vue'
import {
  UiBadge,
  UiButton,
  UiCheckbox,
  UiFormField,
  UiInput,
  UiSelect,
  UiTabs,
} from '@/components/ui'
import type { SystemSettingItem } from '@/types/api'
import { Message } from '@/utils/message'
import { formatDateTimeInAppTimezone } from '@/utils/timezone'

const queryClient = useQueryClient()
const workspaceRef = ref<InstanceType<typeof AiModelWorkspacePanel> | null>(null)
const activeTab = ref('runtime')
const loading = ref(false)
const loaded = ref(false)
const saving = ref(false)
const syncingCatalog = ref(false)

const settingsItems = ref<SystemSettingItem[]>([])
const catalogSyncState = ref<ModelCatalogSyncItem | null>(null)

interface PlatformAiSystemSettingsForm {
  ai_enabled: boolean
  ai_model_catalog_sync_enabled: boolean
  ai_image_transport_mode: string
  ai_agent_stream_idle_timeout_seconds: number
  ai_llm_http_trace_enabled: boolean
}

const systemSettingsForm = reactive<PlatformAiSystemSettingsForm>({
  ai_enabled: true,
  ai_model_catalog_sync_enabled: true,
  ai_image_transport_mode: 'auto',
  ai_agent_stream_idle_timeout_seconds: 60,
  ai_llm_http_trace_enabled: false,
})

const initialSystemSettingsForm = reactive<PlatformAiSystemSettingsForm>({
  ai_enabled: true,
  ai_model_catalog_sync_enabled: true,
  ai_image_transport_mode: 'auto',
  ai_agent_stream_idle_timeout_seconds: 60,
  ai_llm_http_trace_enabled: false,
})

const tabItems = [
  { value: 'runtime', label: '运行策略与参数' },
  { value: 'catalog', label: 'Models.dev 规格目录' },
  { value: 'global-pool', label: '全局公共模型池' },
]

const imageTransportOptions = [
  { label: '自动判定 (auto)', value: 'auto' },
  { label: '对象存储直链 (url)', value: 'url' },
  { label: '内嵌二进制 Base64 (base64)', value: 'base64' },
]

const isDirty = computed(() => {
  return loaded.value && (
    systemSettingsForm.ai_enabled !== initialSystemSettingsForm.ai_enabled ||
    systemSettingsForm.ai_model_catalog_sync_enabled !== initialSystemSettingsForm.ai_model_catalog_sync_enabled ||
    systemSettingsForm.ai_image_transport_mode !== initialSystemSettingsForm.ai_image_transport_mode ||
    systemSettingsForm.ai_agent_stream_idle_timeout_seconds !== initialSystemSettingsForm.ai_agent_stream_idle_timeout_seconds ||
    systemSettingsForm.ai_llm_http_trace_enabled !== initialSystemSettingsForm.ai_llm_http_trace_enabled
  )
})

/** 未取得快照时保持只读，环境变量覆盖项由部署配置管理。 */
function isKeyDisabled(key: string): boolean {
  const item = settingsItems.value.find(s => s.key === key)
  return loading.value || saving.value || !loaded.value || Boolean(item?.is_env_overridden)
}

/** 查询字段的环境变量覆盖状态，用于展示来源。 */
function isKeyEnvOverridden(key: string): boolean {
  const item = settingsItems.value.find(s => s.key === key)
  return Boolean(item?.is_env_overridden)
}

/** 同步时间遵循后端业务时区；历史无时区值统一补 UTC。 */
function formatTimestamp(ts: string | null | undefined): string {
  if (!ts) return '无记录'
  return formatDateTimeInAppTimezone(ts)
}

/** 加载平台 AI 运行策略与目录同步状态。 */
async function loadData(): Promise<void> {
  loading.value = true
  try {
    const [settingsRes, catalogRes] = await Promise.all([
      fetchAdminSettings(),
      getModelCatalogSyncState(),
    ])
    applySettingsSnapshot(settingsRes)
    catalogSyncState.value = catalogRes
    loaded.value = true
  } catch (err) {
    Message.error(getErrorMessage(err, '加载平台 AI 管理数据失败'))
  } finally {
    loading.value = false
  }
}

/** 同时刷新运行策略与全局模型池。 */
async function handleRefreshAll(): Promise<void> {
  await Promise.all([
    loadData(),
    workspaceRef.value?.refresh() ?? Promise.resolve(),
  ])
}

/** 更新策略表单与共享告警快照。 */
function applySettingsSnapshot(snapshot: Awaited<ReturnType<typeof fetchAdminSettings>>): void {
  settingsItems.value = snapshot.items
  queryClient.setQueryData(ADMIN_SETTINGS_QUERY_KEY, snapshot)
  for (const item of snapshot.items) {
    if (item.key in systemSettingsForm) {
      const targetKey = item.key as keyof PlatformAiSystemSettingsForm
      Object.assign(systemSettingsForm, { [targetKey]: item.value })
      Object.assign(initialSystemSettingsForm, { [targetKey]: item.value })
    }
  }
}

/** 保存 AI 运行策略与系统参数。 */
async function handleSaveSettings(): Promise<void> {
  if (!loaded.value || loading.value || saving.value) return
  saving.value = true
  try {
    const payload = Object.fromEntries(Object.entries(systemSettingsForm).filter(([key]) => !isKeyEnvOverridden(key)))
    if ('ai_agent_stream_idle_timeout_seconds' in payload) {
      payload.ai_agent_stream_idle_timeout_seconds = Number(payload.ai_agent_stream_idle_timeout_seconds)
    }
    applySettingsSnapshot(await updateAdminSettings(payload))
    Message.success('平台 AI 策略已更新并即时热生效。')
  } catch (err) {
    Message.error(getErrorMessage(err, '保存平台 AI 策略失败'))
  } finally {
    saving.value = false
  }
}

/** 手动同步 Models.dev 目录并刷新全局模型池。 */
async function handleSyncCatalog(): Promise<void> {
  syncingCatalog.value = true
  try {
    const res = await refreshModelCatalog()
    catalogSyncState.value = res
    await workspaceRef.value?.refresh()
    Message.success('已成功同步 Models.dev 模型目录。')
  } catch (err) {
    Message.error(getErrorMessage(err, '同步 Models.dev 目录失败'))
  } finally {
    syncingCatalog.value = false
  }
}

onMounted(() => {
  void loadData()
})
</script>
