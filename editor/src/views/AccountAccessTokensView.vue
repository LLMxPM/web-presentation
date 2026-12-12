<!-- 文件功能：管理用户个人访问令牌（PAT），提供创建、配置编辑、密钥重置、明文密钥单次展示与即时吊销功能。 -->
<template>
  <div class="space-y-4 pb-12">
    <SettingsPageHeader
      title="个人访问令牌 (PAT)"
      description="用于通过 External API、CLI（wp）及桌面开发工具安全访问工作空间资源。"
    >
      <template #actions>
        <div class="flex items-center gap-2">
          <UiButton variant="secondary" @click="goToCliGuide">
            <template #icon><Terminal class="h-4 w-4" /></template>
            桌面 Agent 接入指南
          </UiButton>
          <UiButton variant="primary" @click="openCreateDialog">
            <template #icon><Key class="h-4 w-4" /></template>
            创建新令牌
          </UiButton>
        </div>
      </template>
    </SettingsPageHeader>

    <section class="grid grid-cols-1 gap-3 sm:grid-cols-3" aria-label="访问令牌概览">
      <div class="rounded-lg border border-border bg-surface px-4 py-3">
        <div class="text-xs text-text-secondary">活跃令牌</div>
        <div class="mt-1 text-xl font-semibold text-text-strong">{{ activeTokenCount }}</div>
        <div class="mt-0.5 text-xs text-text-muted">可立即调用 API</div>
      </div>
      <div class="rounded-lg border border-border bg-surface px-4 py-3">
        <div class="text-xs text-text-secondary">已过期</div>
        <div class="mt-1 text-xl font-semibold text-warning-strong">{{ expiredTokenCount }}</div>
        <div class="mt-0.5 text-xs text-text-muted">可编辑有效期后恢复使用</div>
      </div>
      <div class="rounded-lg border border-border bg-surface px-4 py-3">
        <div class="text-xs text-text-secondary">活跃令牌上限</div>
        <div class="mt-1 text-xl font-semibold text-text-strong">
          {{ activeTokenCount }}<span v-if="maxActiveTokens !== null" class="text-sm font-normal text-text-muted"> / {{ maxActiveTokens }}</span>
        </div>
        <div class="mt-0.5 text-xs text-text-muted">吊销或过期令牌不占用上限</div>
      </div>
    </section>

    <!-- Token Table -->
    <div class="overflow-hidden rounded-xl border border-border bg-surface shadow-sm">
      <div class="flex items-center justify-between gap-3 border-b border-border px-4 py-3 bg-canvas/30">
        <div class="flex items-center gap-2">
          <span class="text-sm font-semibold text-text-strong">令牌列表</span>
          <span class="rounded-full border border-border-muted bg-surface px-2 py-0.5 text-xs text-text-muted">{{ tokens.length }}</span>
        </div>
        <span class="shrink-0 text-xs text-text-muted">可按需调整权限范围与有效期</span>
      </div>
      <div v-if="loading" class="p-8 text-center text-sm text-text-muted">
        正在加载访问令牌...
      </div>
      <div v-else-if="tokens.length === 0" class="p-12 text-center space-y-4">
        <ShieldAlert class="w-10 h-10 text-text-disabled mx-auto" />
        <div class="space-y-1">
          <p class="text-base font-semibold text-text">暂无访问令牌</p>
          <p class="text-sm text-text-secondary max-w-md mx-auto">
            创建个人访问令牌后，您可以在本地命令行或通过 Cursor、Claude 等桌面智能体直接调用平台 API 与创作页面。
          </p>
        </div>
        <div class="flex flex-wrap items-center justify-center gap-3 pt-1">
          <UiButton variant="primary" size="sm" @click="openCreateDialog">创建首个令牌</UiButton>
          <UiButton variant="secondary" size="sm" @click="goToCliGuide">
            <template #icon><Terminal class="h-4 w-4" /></template>
            查看桌面 Agent 接入指南 &rarr;
          </UiButton>
        </div>
      </div>
      <div v-else class="overflow-x-auto">
        <table class="w-full min-w-[980px] table-fixed text-left text-sm">
          <thead class="border-b border-border bg-canvas text-xs font-semibold uppercase text-text-muted">
            <tr>
              <th class="w-48 px-4 py-3.5">令牌名称</th>
              <th class="w-48 px-4 py-3.5">标识</th>
              <th class="px-4 py-3.5">权限 Scope</th>
              <th class="w-28 px-4 py-3.5">状态</th>
              <th class="w-40 px-4 py-3.5">最后使用</th>
              <th class="w-40 px-4 py-3.5">到期时间</th>
              <th class="w-48 px-4 py-3.5 text-right">操作</th>
            </tr>
          </thead>
          <tbody class="divide-y divide-border-muted">
            <tr v-for="item in tokens" :key="item.id" class="transition-colors hover:bg-surface-muted/50">
              <td class="px-4 py-3.5">
                <div class="truncate font-medium text-text">{{ item.name }}</div>
                <div class="mt-0.5 truncate text-[11px] text-text-muted">
                  {{ formatWorkspaceAuthorization(item) }}
                </div>
              </td>
              <td class="truncate px-4 py-3.5 font-mono text-xs text-text-secondary">
                {{ item.token_masked }}
              </td>
              <td class="px-4 py-3.5">
                <div class="flex max-h-16 flex-wrap gap-1 overflow-y-auto">
                  <span
                    v-for="scope in item.scopes"
                    :key="scope"
                    class="inline-block rounded border border-border-muted bg-surface-muted px-1.5 py-0.5 text-[11px] font-mono text-text-secondary"
                  >
                    {{ scope }}
                  </span>
                </div>
              </td>
              <td class="px-4 py-3.5">
                <UiBadge v-if="item.revoked_at" tone="neutral">已吊销</UiBadge>
                <UiBadge v-else-if="!item.is_active" tone="warning">已过期</UiBadge>
                <UiBadge v-else tone="success">活跃中</UiBadge>
              </td>
              <td class="px-4 py-3.5 text-xs text-text-secondary">
                <div v-if="item.last_used_at">
                  <div>{{ formatDateTime(item.last_used_at) }}</div>
                  <div v-if="item.last_used_ip" class="text-text-disabled text-[11px] font-mono">{{ item.last_used_ip }}</div>
                </div>
                <span v-else class="text-text-disabled">从未</span>
              </td>
              <td class="px-4 py-3.5 text-xs text-text-secondary">
                {{ item.expires_at ? formatDateTime(item.expires_at) : '长期有效' }}
              </td>
              <td class="px-4 py-3.5 text-right">
                <div class="flex justify-end gap-1">
                  <UiButton
                    v-if="!item.revoked_at"
                    variant="ghost"
                    size="sm"
                    @click="openEditDialog(item)"
                  >
                    <template #icon><SquarePen class="h-3.5 w-3.5" /></template>
                    编辑
                  </UiButton>
                  <UiButton
                    v-if="!item.revoked_at"
                    variant="ghost"
                    size="sm"
                    @click="openResetConfirm(item)"
                  >
                    <template #icon><RotateCw class="h-3.5 w-3.5" /></template>
                    重置
                  </UiButton>
                  <UiButton
                    v-if="item.is_active"
                    variant="ghost"
                    size="sm"
                    class="text-danger hover:bg-danger-muted hover:text-danger-strong"
                    @click="openRevokeConfirm(item)"
                  >
                    吊销
                  </UiButton>
                  <span v-if="item.revoked_at" class="text-xs text-text-disabled">-</span>
                </div>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>

    <!-- Create Dialog -->
    <UiDialog
      :open="createDialogOpen"
      :title="editingToken ? '编辑个人访问令牌' : '创建个人访问令牌'"
      size="standard"
      @update:open="handleTokenDialogVisibility"
    >
      <div class="space-y-4 max-h-[70vh] overflow-y-auto pr-1">
        <UiFormField label="令牌名称" required :error="formErrors.name" v-slot="field">
          <UiInput
            v-model="createForm.name"
            placeholder="例如：CLI-MacBook-Pro 或 CI-Build-Worker"
            :input-id="field.inputId"
            :described-by="field.describedBy"
            :invalid="field.invalid"
          />
        </UiFormField>

        <UiFormField :label="editingToken ? '有效期限（可选）' : '有效期限'" :required="!editingToken" v-slot="field">
          <UiSelect
            v-model="createForm.expires_in_days"
            :options="editingToken ? editExpiresOptions : expiresOptions"
            :input-id="field.inputId"
          />
          <p v-if="editingToken && !editingToken.is_active" class="mt-2 text-xs text-warning-strong">
            当前令牌已过期；保持当前设置不会恢复使用，只有选择新的有效期限后才会重新激活。
          </p>
        </UiFormField>

        <!-- Workspace selection -->
        <UiFormField label="授权工作空间" required :error="formErrors.workspaces">
          <UiSegmentedControl
            v-model="createForm.workspace_authorization"
            aria-label="工作空间授权范围"
            :options="workspaceAuthorizationOptions"
          />
          <p v-if="createForm.workspace_authorization === 'all'" class="mt-2 text-xs text-text-secondary">
            可访问你当前及未来加入的所有工作空间。每次访问都受空间角色和令牌权限共同限制。
          </p>
          <div v-else class="mt-2 border border-border rounded-lg p-3 max-h-40 overflow-y-auto space-y-2 bg-canvas">
            <div
              v-for="ws in availableWorkspaces"
              :key="ws.id"
              class="flex items-center gap-2 cursor-pointer select-none"
              @click="toggleWorkspace(ws.id)"
            >
              <UiCheckbox
                :model-value="createForm.workspace_ids.includes(ws.id)"
                @click.stop
                @update:model-value="toggleWorkspace(ws.id)"
              />
              <span class="text-sm font-medium text-text">{{ ws.name }}</span>
              <span class="text-xs text-text-disabled font-mono">(ID: {{ ws.id }})</span>
            </div>
          </div>
        </UiFormField>

        <!-- Scope selection -->
        <UiFormField label="授权权限 Scope" required :error="formErrors.scopes">
          <div class="flex items-center justify-between mb-2">
            <span class="text-xs text-text-secondary">选择该令牌可执行的操作范围</span>
            <div class="space-x-2 text-xs">
              <UiButton variant="ghost" size="xs" @click="selectAllScopes">全选</UiButton>
              <UiButton variant="ghost" size="xs" @click="createForm.scopes = []">清空</UiButton>
            </div>
          </div>
          <div class="border border-border rounded-lg p-3 max-h-56 overflow-y-auto space-y-2.5 bg-canvas divide-y divide-border-muted">
            <div
              v-for="scopeInfo in availableScopes"
              :key="scopeInfo.scope"
              class="pt-2 first:pt-0 flex items-start gap-2.5 cursor-pointer select-none"
              @click="toggleScope(scopeInfo.scope)"
            >
              <UiCheckbox
                class="mt-0.5"
                :model-value="createForm.scopes.includes(scopeInfo.scope)"
                @click.stop
                @update:model-value="toggleScope(scopeInfo.scope)"
              />
              <div class="flex-1">
                <div class="flex items-center gap-2">
                  <span class="text-xs font-mono font-semibold text-text">{{ scopeInfo.scope }}</span>
                  <span class="text-[10px] text-text-disabled">({{ scopeInfo.operation_count }} 项操作)</span>
                </div>
                <p class="text-xs text-text-secondary mt-0.5">{{ scopeInfo.description }}</p>
              </div>
            </div>
          </div>
        </UiFormField>
      </div>

      <template #footer>
        <UiButton variant="ghost" @click="closeTokenDialog">取消</UiButton>
        <UiButton variant="primary" :loading="editingToken ? updating : creating" @click="handleTokenSubmit">
          {{ editingToken ? '保存修改' : '生成令牌' }}
        </UiButton>
      </template>
    </UiDialog>

    <!-- Reset Confirm Dialog -->
    <UiDialog
      :open="resetDialogOpen"
      title="重置访问令牌"
      size="standard"
      @update:open="resetDialogOpen = $event"
    >
      <div class="space-y-4">
        <div class="p-3.5 rounded-lg bg-warning-muted/40 border border-warning-strong/30 flex items-start gap-3">
          <ShieldAlert class="w-5 h-5 text-warning-strong flex-shrink-0 mt-0.5" />
          <div class="text-xs text-text space-y-1">
            <p class="font-semibold text-warning-strong">确定要重置令牌「{{ tokenToReset?.name }}」吗？</p>
            <p>
              重置将<strong>立即使当前的旧令牌失效</strong>，并为您生成一个全新密钥。使用旧密钥的所有 CLI、自动化脚本及 API 请求将立即无法访问。
            </p>
          </div>
        </div>

        <p class="text-xs text-text-secondary">
          原令牌的名称、工作空间授权和权限 Scope 将完全保留。新令牌明文仅在重置成功后展示一次。
        </p>

        <UiFormField
          :label="tokenToReset && !tokenToReset.is_active ? '有效期限（当前已过期，请重新指定）' : '有效期限'"
          :required="Boolean(tokenToReset && !tokenToReset.is_active)"
          v-slot="field"
        >
          <UiSelect
            v-model="resetForm.expires_in_days"
            :options="tokenToReset && !tokenToReset.is_active ? expiresOptions : editExpiresOptions"
            :input-id="field.inputId"
          />
          <p v-if="tokenToReset && !tokenToReset.is_active" class="mt-2 text-xs text-warning-strong">
            当前令牌已过期；重置后将重新激活并按所选期限生效。
          </p>
        </UiFormField>
      </div>

      <template #footer>
        <UiButton variant="ghost" @click="resetDialogOpen = false">取消</UiButton>
        <UiButton variant="danger" :loading="resetting" @click="handleResetToken">
          确认重置并生成新密钥
        </UiButton>
      </template>
    </UiDialog>

    <!-- Token Created / Reset Success Dialog -->
    <UiDialog
      :open="successDialogOpen"
      :title="successDialogTitle"
      size="wide"
      :panel-style="{ height: 'auto', maxHeight: 'calc(100dvh - 3rem)' }"
      @update:open="successDialogOpen = $event"
    >
      <div class="space-y-3.5">
        <!-- 整合卡片：令牌明文与安全警示合并 -->
        <div class="rounded-ui-xl border border-warning-strong/30 bg-warning-muted/20 p-3.5 space-y-2">
          <div class="flex items-center gap-2 text-xs">
            <ShieldAlert class="w-4 h-4 text-warning-strong shrink-0" />
            <span class="font-bold text-warning-strong">请妥善保存访问令牌：</span>
            <span class="text-xs text-text-secondary">出于安全原因，完整明文仅显示一次，离开本页面后将无法找回。</span>
          </div>

          <div class="flex items-center gap-2">
            <UiInput
              data-testid="token-secret-input"
              :model-value="createdTokenSecret"
              class="font-mono text-xs bg-surface"
              readonly
            />
            <UiButton variant="secondary" size="sm" class="shrink-0" @click="copySecret">
              <template #icon><Copy class="w-4 h-4 mr-1" /></template>
              复制令牌
            </UiButton>
          </div>
        </div>

        <!-- 重置成功时的模式切换：单行简洁分段 -->
        <div v-if="isResetSuccess" class="flex items-center justify-between text-xs px-0.5">
          <span class="font-semibold text-text-secondary">配置模式：</span>
          <UiSegmentedControl
            v-model="resetDialogMode"
            :options="resetModeOptions"
            class="w-48"
            aria-label="重置后续配置模式"
          />
        </div>

        <!-- 核心推荐：一键发给智能体提示词卡片 -->
        <div class="rounded-ui-xl border border-accent/30 bg-accent/5 p-3.5 space-y-2.5">
          <div class="flex flex-wrap items-center justify-between gap-2.5">
            <div class="flex items-center gap-2 min-w-0">
              <Bot class="h-4 w-4 text-accent shrink-0" />
              <span class="text-xs font-bold text-text-strong truncate">一键发给智能体（推荐）</span>
              <UiBadge tone="accent" size="sm" class="shrink-0">自动配置</UiBadge>
            </div>

            <UiButton variant="primary" size="xs" @click="copyAgentPrompt">
              <template #icon><Copy class="h-3.5 w-3.5" /></template>
              复制提示词给智能体
            </UiButton>
          </div>
          <p class="text-xs text-text-secondary">
            将以下指令直接发送给 Cursor、Claude Desktop 或 Codex 等桌面智能体，AI 将自动为您完成环境检查、CLI 安装、平台登录与技能配置：
          </p>
          <UiInput
            data-testid="agent-prompt-textarea"
            type="textarea"
            :model-value="currentAgentPrompt"
            readonly
            :rows="5"
            class="font-mono text-xs"
          />
        </div>

        <!-- 终端手动操作命令 -->
        <div class="text-xs text-text-secondary space-y-1.5 border-t border-border pt-2.5">
          <div class="flex items-center justify-between">
            <span class="font-semibold text-text">终端手动登录指令速查：</span>
            <UiButton variant="ghost" size="xs" @click="copyCode(manualLoginCmd)">
              <template #icon><Copy class="h-3 w-3" /></template>
              复制登录命令
            </UiButton>
          </div>
          <p>CLI 快速登录：<code class="font-mono bg-surface-muted px-1.5 py-0.5 rounded text-accent">{{ manualLoginCmd }}</code></p>
          <p>HTTP 调用方式：在请求头中附带 <code class="font-mono bg-surface-muted px-1.5 py-0.5 rounded">Authorization: Bearer &lt;YOUR_TOKEN&gt;</code></p>
        </div>
      </div>

      <template #footer>
        <UiButton variant="primary" @click="successDialogOpen = false">我已安全保存令牌</UiButton>
      </template>
    </UiDialog>

    <!-- Revoke Confirm Dialog -->
    <UiDialog
      :open="revokeDialogOpen"
      title="吊销访问令牌"
      size="compact"
      @update:open="revokeDialogOpen = $event"
    >
      <div class="space-y-3">
        <p class="text-sm text-text">
          确定要吊销令牌 <strong>{{ tokenToRevoke?.name }}</strong> 吗？
        </p>
        <p class="text-xs text-text-secondary">
          吊销后，使用该令牌的所有 CLI、自动化脚本及 API 请求将立即失效且不可恢复。
        </p>
      </div>

      <template #footer>
        <UiButton variant="ghost" @click="revokeDialogOpen = false">取消</UiButton>
        <UiButton variant="danger" :loading="revoking" @click="handleRevokeToken">
          确认吊销
        </UiButton>
      </template>
    </UiDialog>
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Bot, Copy, Key, RotateCw, ShieldAlert, SquarePen, Terminal } from '@lucide/vue'

import {
  createAccessToken,
  listAccessTokens,
  listAccessTokenScopes,
  resetAccessToken,
  revokeAccessToken,
  updateAccessToken,
} from '@/api/accessTokens'
import { listWorkspaces } from '@/api/catalog'
import { getErrorMessage } from '@/api/http'
import { UiBadge, UiButton, UiCheckbox, UiDialog, UiFormField, UiInput, UiSegmentedControl, UiSelect } from '@/components/ui'
import SettingsPageHeader from '@/components/layout/SettingsPageHeader.vue'
import type { SelectOption } from '@/components/ui/select'
import type {
  ApiAccessTokenItem,
  ApiAccessTokenResetRequest,
  ApiAccessTokenScopeInfo,
  ApiAccessTokenUpdateRequest,
} from '@/types/accessTokens'
import type { WorkspaceItem } from '@/types/api'
import { Message } from '@/utils/message'
import { formatDateTime } from '@/utils/format'
import { copyTextToClipboard } from '@/utils/clipboard'
import {
  buildAgentInstallPrompt,
  buildAgentReLoginPrompt,
  buildManualLoginCommand,
  resolveCurrentEndpoint,
} from '@/utils/cli-prompts'

const router = useRouter()
const route = useRoute()

const loading = ref(false)
const tokens = ref<ApiAccessTokenItem[]>([])
const availableScopes = ref<ApiAccessTokenScopeInfo[]>([])
const availableWorkspaces = ref<WorkspaceItem[]>([])
const maxActiveTokens = ref<number | null>(null)
const activeTokenCount = computed(() => tokens.value.filter((token) => token.is_active).length)
const expiredTokenCount = computed(() => tokens.value.filter((token) => !token.revoked_at && !token.is_active).length)

const isResetSuccess = ref(false)
const resetDialogMode = ref<'relogin' | 'install'>('relogin')

const resetModeOptions = [
  { label: '重新登录', value: 'relogin' },
  { label: '全新安装', value: 'install' },
]

const currentEndpoint = computed(() => resolveCurrentEndpoint())

const currentAgentPrompt = computed(() => {
  const endpoint = currentEndpoint.value
  if (isResetSuccess.value && resetDialogMode.value === 'relogin') {
    return buildAgentReLoginPrompt({
      endpoint,
      token: createdTokenSecret.value,
    })
  }
  return buildAgentInstallPrompt({
    endpoint,
    token: createdTokenSecret.value,
  })
})

const manualLoginCmd = computed(() =>
  buildManualLoginCommand(currentEndpoint.value, createdTokenSecret.value)
)

function goToCliGuide() {
  void router.push('/settings/account/cli')
}

async function copyAgentPrompt() {
  await copyTextToClipboard(
    currentAgentPrompt.value,
    '智能体提示词已复制！请直接粘贴给 Cursor / Claude 等 AI 助手。'
  )
}

async function copyCode(code: string) {
  await copyTextToClipboard(code, '命令已复制到剪贴板。')
}


const expiresOptions: SelectOption[] = [
  { label: '7 天', value: 7 },
  { label: '30 天（推荐）', value: 30 },
  { label: '90 天', value: 90 },
  { label: '180 天', value: 180 },
  { label: '365 天', value: 365 },
  { label: '长期有效', value: 'never' },
]

const workspaceAuthorizationOptions = [
  { label: '所有工作空间', value: 'all' },
  { label: '指定工作空间', value: 'selected' },
]

type WorkspaceAuthorization = 'all' | 'selected'
type ExpirationSelection = number | 'never' | 'unchanged'

const createDialogOpen = ref(false)
const creating = ref(false)
const updating = ref(false)
const editingToken = ref<ApiAccessTokenItem | null>(null)
const createForm = reactive({
  name: '',
  expires_in_days: 30 as ExpirationSelection,
  workspace_authorization: 'selected' as WorkspaceAuthorization,
  workspace_ids: [] as number[],
  scopes: [] as string[],
})
const formErrors = reactive({
  name: '',
  workspaces: '',
  scopes: '',
})

const resetDialogOpen = ref(false)
const resetting = ref(false)
const tokenToReset = ref<ApiAccessTokenItem | null>(null)
const resetForm = reactive({
  expires_in_days: 'unchanged' as ExpirationSelection,
})

const successDialogOpen = ref(false)
const successDialogTitle = ref('令牌创建成功')
const createdTokenSecret = ref('')

const revokeDialogOpen = ref(false)
const revoking = ref(false)
const tokenToRevoke = ref<ApiAccessTokenItem | null>(null)

/** 生成人类可读的工作空间授权范围，避免把空 ID 列表误解为无权限。 */
function formatWorkspaceAuthorization(item: ApiAccessTokenItem): string {
  if (item.all_workspaces) return '所有工作空间'
  if (item.workspace_ids.length === 0) return '未授权工作空间'
  if (item.workspace_ids.length === 1) {
    const workspace = availableWorkspaces.value.find((candidate) => candidate.id === item.workspace_ids[0])
    return workspace?.name ?? `工作空间 ID: ${item.workspace_ids[0]}`
  }
  return `${item.workspace_ids.length} 个指定工作空间`
}

const editExpiresOptions = computed<SelectOption[]>(() => {
  return [
    { label: '保持当前设置', value: 'unchanged' },
    ...expiresOptions,
  ]
})

async function loadData() {
  loading.value = true
  try {
    const [tokensRes, scopesRes, wsRes] = await Promise.all([
      listAccessTokens(),
      listAccessTokenScopes(),
      listWorkspaces({ page: 1, page_size: 100 }),
    ])
    tokens.value = tokensRes.items
    maxActiveTokens.value = tokensRes.max_active_tokens
    availableScopes.value = scopesRes
    availableWorkspaces.value = wsRes.items
  } catch (err) {
    Message.error(getErrorMessage(err, '加载访问令牌列表失败'))
  } finally {
    loading.value = false
  }
}

function openCreateDialog() {
  editingToken.value = null
  createForm.name = ''
  createForm.expires_in_days = 30
  createForm.workspace_authorization = 'selected'
  createForm.workspace_ids = availableWorkspaces.value.map((w) => w.id)
  createForm.scopes = availableScopes.value.map((s) => s.scope)
  formErrors.name = ''
  formErrors.workspaces = ''
  formErrors.scopes = ''
  createDialogOpen.value = true
}

/** 打开编辑弹窗并复制当前配置，避免用户取消时污染列表数据。 */
function openEditDialog(item: ApiAccessTokenItem) {
  if (item.revoked_at) return
  editingToken.value = item
  createForm.name = item.name
  createForm.expires_in_days = 'unchanged'
  createForm.workspace_authorization = item.all_workspaces ? 'all' : 'selected'
  createForm.workspace_ids = [...item.workspace_ids]
  createForm.scopes = [...item.scopes]
  formErrors.name = ''
  formErrors.workspaces = ''
  formErrors.scopes = ''
  createDialogOpen.value = true
}

function closeTokenDialog() {
  createDialogOpen.value = false
  editingToken.value = null
}

function handleTokenDialogVisibility(open: boolean) {
  if (open) {
    createDialogOpen.value = true
  } else {
    closeTokenDialog()
  }
}

function toggleWorkspace(wsId: number) {
  const index = createForm.workspace_ids.indexOf(wsId)
  if (index >= 0) {
    createForm.workspace_ids.splice(index, 1)
  } else {
    createForm.workspace_ids.push(wsId)
  }
}

function toggleScope(scope: string) {
  const index = createForm.scopes.indexOf(scope)
  if (index >= 0) {
    createForm.scopes.splice(index, 1)
  } else {
    createForm.scopes.push(scope)
  }
}

function selectAllScopes() {
  createForm.scopes = availableScopes.value.map((s) => s.scope)
}

function validateTokenForm(): boolean {
  let hasError = false
  if (!createForm.name.trim()) {
    formErrors.name = '请输入令牌名称'
    hasError = true
  } else {
    formErrors.name = ''
  }

  if (createForm.workspace_authorization === 'selected' && createForm.workspace_ids.length === 0) {
    formErrors.workspaces = '请至少选择一个授权工作空间'
    hasError = true
  } else {
    formErrors.workspaces = ''
  }

  if (createForm.scopes.length === 0) {
    formErrors.scopes = '请至少选择一项权限 Scope'
    hasError = true
  } else {
    formErrors.scopes = ''
  }

  return !hasError
}

async function handleTokenSubmit() {
  if (!validateTokenForm()) return

  const basePayload = {
    name: createForm.name.trim(),
    all_workspaces: createForm.workspace_authorization === 'all',
    workspace_ids: createForm.workspace_authorization === 'all' ? [] : createForm.workspace_ids,
    scopes: createForm.scopes,
  }

  if (editingToken.value) {
    const payload: ApiAccessTokenUpdateRequest = { ...basePayload }
    if (createForm.expires_in_days !== 'unchanged') {
      payload.expires_in_days = createForm.expires_in_days === 'never' ? null : createForm.expires_in_days
    }
    updating.value = true
    try {
      await updateAccessToken(editingToken.value.id, payload)
      Message.success('访问令牌配置已更新')
      closeTokenDialog()
      await loadData()
    } catch (err) {
      Message.error(getErrorMessage(err, '更新访问令牌失败'))
    } finally {
      updating.value = false
    }
    return
  }

  creating.value = true
  try {
    const expiresInDays = createForm.expires_in_days === 'never' ? null : createForm.expires_in_days
    if (expiresInDays === 'unchanged') return
    const payload = { ...basePayload, expires_in_days: expiresInDays }
    const res = await createAccessToken(payload)
    closeTokenDialog()
    isResetSuccess.value = false
    resetDialogMode.value = 'relogin'
    createdTokenSecret.value = res.token
    successDialogTitle.value = '令牌创建成功'
    successDialogOpen.value = true
    await loadData()
  } catch (err) {
    Message.error(getErrorMessage(err, '创建访问令牌失败'))
  } finally {
    creating.value = false
  }
}

async function copySecret() {
  try {
    await navigator.clipboard.writeText(createdTokenSecret.value)
    Message.success('令牌已复制到剪贴板')
  } catch {
    Message.warning('复制失败，请手动选中文本进行复制')
  }
}

function openResetConfirm(item: ApiAccessTokenItem) {
  if (item.revoked_at) return
  tokenToReset.value = item
  resetForm.expires_in_days = item.is_active ? 'unchanged' : 30
  resetDialogOpen.value = true
}

async function handleResetToken() {
  if (!tokenToReset.value) return
  resetting.value = true
  try {
    const payload: ApiAccessTokenResetRequest = {}
    if (resetForm.expires_in_days !== 'unchanged') {
      payload.expires_in_days = resetForm.expires_in_days === 'never' ? null : resetForm.expires_in_days
    }
    const res = await resetAccessToken(tokenToReset.value.id, payload)
    resetDialogOpen.value = false
    isResetSuccess.value = true
    resetDialogMode.value = 'relogin'
    createdTokenSecret.value = res.token
    successDialogTitle.value = '令牌重置成功'
    successDialogOpen.value = true
    await loadData()
    Message.success('访问令牌已成功重置')
  } catch (err) {
    Message.error(getErrorMessage(err, '重置访问令牌失败'))
  } finally {
    resetting.value = false
  }
}

function openRevokeConfirm(item: ApiAccessTokenItem) {
  tokenToRevoke.value = item
  revokeDialogOpen.value = true
}

async function handleRevokeToken() {
  if (!tokenToRevoke.value) return
  revoking.value = true
  try {
    await revokeAccessToken(tokenToRevoke.value.id)
    Message.success('令牌已成功吊销')
    revokeDialogOpen.value = false
    await loadData()
  } catch (err) {
    Message.error(getErrorMessage(err, '吊销令牌失败'))
  } finally {
    revoking.value = false
  }
}

watch(
  () => route.query.action,
  (action) => {
    if (action === 'create') {
      openCreateDialog()
      void router.replace({
        path: route.path,
        query: { ...route.query, action: undefined },
      })
    }
  }
)

onMounted(async () => {
  await loadData()
  if (route.query.action === 'create') {
    await nextTick()
    openCreateDialog()
    void router.replace({
      path: route.path,
      query: { ...route.query, action: undefined },
    })
  }
})
</script>
