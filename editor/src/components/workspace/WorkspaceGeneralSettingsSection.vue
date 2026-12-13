<!-- 文件功能：承载当前工作空间的常规信息维护、默认主题设置以及归档/退出等危险操作。 -->
<template>
  <div class="space-y-5">
    <!-- 基础信息与默认配置 -->
    <section class="rounded-ui-xl border border-border bg-surface p-5 shadow-xs">
      <div class="flex flex-wrap items-start justify-between gap-3 border-b border-border-muted pb-4">
        <div class="min-w-0">
          <h2 class="text-base font-semibold text-text-strong">基础信息与默认配置</h2>
          <p class="mt-0.5 text-xs text-text-muted">
            管理工作空间名称、描述与新建项目时的默认主题。编码创建后不可修改。
          </p>
        </div>
        <UiBadge :tone="isOwner ? 'accent' : 'neutral'">
          我的角色：{{ roleLabels[workspace.my_role || ''] || '成员' }}
        </UiBadge>
      </div>

      <!-- 只读概览元信息 -->
      <dl class="mt-4 grid gap-3 rounded-ui-lg border border-border-muted bg-canvas/60 p-3.5 text-xs sm:grid-cols-2 lg:grid-cols-4">
        <div class="min-w-0">
          <dt class="font-medium text-text-muted">空间编码</dt>
          <dd class="mt-1 flex items-center gap-1.5">
            <code class="truncate font-mono text-xs font-semibold text-text-strong">{{ workspace.code }}</code>
            <UiButton variant="ghost" size="xs" @click="copyCode">
              <Copy class="h-3 w-3" />
              复制
            </UiButton>
          </dd>
        </div>
        <div class="min-w-0">
          <dt class="font-medium text-text-muted">所有者</dt>
          <dd class="mt-1 truncate font-semibold text-text-emphasis">
            {{ workspace.owner_summary ? `${workspace.owner_summary.display_name} (@${workspace.owner_summary.username})` : '-' }}
          </dd>
        </div>
        <div>
          <dt class="font-medium text-text-muted">在册成员</dt>
          <dd class="mt-1 font-semibold text-text-emphasis">{{ workspace.member_count }} 位</dd>
        </div>
        <div>
          <dt class="font-medium text-text-muted">最近更新</dt>
          <dd class="mt-1 font-semibold text-text-emphasis">{{ formatDateTime(workspace.updated_at) }}</dd>
        </div>
      </dl>

      <!-- 编辑表单（所有者可修改，非所有者只读展示） -->
      <div v-if="isOwner" class="mt-5 space-y-4">
        <div class="grid gap-4 lg:grid-cols-2">
          <UiFormField label="工作空间名称" required :error="errors.name">
            <template #default="field">
              <UiInput
                v-model="form.name"
                :input-id="field.inputId"
                :described-by="field.describedBy"
                :invalid="field.invalid"
                placeholder="给工作空间起个清晰的名字"
                required
              />
            </template>
          </UiFormField>

          <UiFormField label="默认主题" hint="新建项目或组件预览未指定主题时使用的工作空间默认主题">
            <UiSelect
              v-model="form.defaultThemeKey"
              :options="themeOptions"
              :disabled="themesLoading"
              placeholder="选择默认主题"
            />
          </UiFormField>
        </div>

        <UiFormField label="工作空间描述">
          <template #default="field">
            <UiInput
              v-model="form.description"
              type="textarea"
              :rows="3"
              :input-id="field.inputId"
              :described-by="field.describedBy"
              placeholder="补充此工作空间的用途、团队归属或内容规范"
            />
          </template>
        </UiFormField>

        <div class="flex flex-wrap items-center justify-end gap-2 border-t border-border-muted pt-4">
          <UiButton variant="ghost" :disabled="!isDirty || saving" @click="syncForm">重置</UiButton>
          <UiButton variant="primary" :loading="saving" :disabled="!isDirty" @click="handleSave">
            保存修改
          </UiButton>
        </div>
      </div>

      <dl v-else class="mt-5 space-y-3 text-sm">
        <div class="rounded-ui-lg border border-border-muted bg-canvas/40 p-3.5">
          <dt class="text-xs font-medium text-text-muted">工作空间名称</dt>
          <dd class="mt-1 font-semibold text-text-strong">{{ workspace.name }}</dd>
        </div>
        <div class="rounded-ui-lg border border-border-muted bg-canvas/40 p-3.5">
          <dt class="text-xs font-medium text-text-muted">工作空间描述</dt>
          <dd class="mt-1 whitespace-pre-wrap text-text-secondary">
            {{ workspace.description || '暂无工作空间描述。' }}
          </dd>
        </div>
        <div class="rounded-ui-lg border border-border-muted bg-canvas/40 p-3.5">
          <dt class="text-xs font-medium text-text-muted">默认主题</dt>
          <dd class="mt-1 font-mono text-xs text-text-emphasis">
            {{ workspace.default_theme_key || '未指定' }}
          </dd>
        </div>
      </dl>
    </section>

    <!-- 危险操作区 -->
    <section
      class="rounded-ui-xl border p-5"
      :class="isOwner ? 'border-warning-border bg-warning-muted/20' : 'border-danger-border bg-danger-muted/15'"
    >
      <div class="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
        <div class="min-w-0 space-y-1">
          <div class="flex items-center gap-2">
            <AlertTriangle class="h-4 w-4 shrink-0" :class="isOwner ? 'text-warning-strong' : 'text-danger-strong'" />
            <h2 class="text-base font-semibold" :class="isOwner ? 'text-warning-strong' : 'text-danger-strong'">
              {{ isOwner ? '归档工作空间' : '退出工作空间' }}
            </h2>
          </div>
          <p v-if="isOwner" class="text-xs leading-5 text-text-secondary">
            归档后会暂停所有成员对本空间的访问，自动撤回尚未处理的邀请并停止在途任务。归档后可在「全部工作空间 → 已归档」中随时恢复。
          </p>
          <p v-else class="text-xs leading-5 text-text-secondary">
            退出后将停止你在当前空间的进行中任务并失去访问权限；你曾参与创作的项目与内容仍保留在空间内，重新加入需要新的邀请。
          </p>
        </div>

        <UiButton
          v-if="isOwner"
          variant="secondary"
          class="shrink-0 border-warning-border text-warning-strong hover:bg-warning-muted"
          :loading="dangerBusy"
          @click="handleArchive"
        >
          <Archive class="h-4 w-4" />
          归档此空间
        </UiButton>
        <UiButton
          v-else
          variant="danger"
          class="shrink-0"
          :loading="dangerBusy"
          @click="handleLeave"
        >
          <LogOut class="h-4 w-4" />
          退出空间
        </UiButton>
      </div>
    </section>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { AlertTriangle, Archive, Copy, LogOut } from '@lucide/vue'

import { updateWorkspace } from '@/api/catalog'
import { getErrorMessage } from '@/api/http'
import { membership, roleLabels } from '@/api/membership'
import { listWorkspaceThemes } from '@/api/themes'
import { UiBadge, UiButton, UiFormField, UiInput, UiSelect } from '@/components/ui'
import type { SelectOption } from '@/components/ui/select'
import type { WorkspaceItem, WorkspaceThemeItem } from '@/types/api'
import { formatDateTime } from '@/utils/format'
import { createConfirm, Message } from '@/utils/message'

const NO_DEFAULT_THEME_VALUE = '__none__'

const props = defineProps<{
  /** 当前工作空间详情对象。 */
  workspace: WorkspaceItem
}>()

const emit = defineEmits<{
  updated: [workspace: WorkspaceItem]
  archived: [workspaceId: number]
  left: [workspaceId: number]
}>()

const isOwner = computed(() => props.workspace.my_role === 'owner')
const saving = ref(false)
const dangerBusy = ref(false)
const themesLoading = ref(false)
const themes = ref<WorkspaceThemeItem[]>([])

const form = reactive({
  name: '',
  description: '',
  defaultThemeKey: NO_DEFAULT_THEME_VALUE,
})

const errors = reactive({
  name: '',
})

const themeOptions = computed<SelectOption[]>(() => {
  const options: SelectOption[] = [{ label: '不指定默认主题', value: NO_DEFAULT_THEME_VALUE }]
  const knownKeys = new Set<string>()
  for (const theme of themes.value) {
    knownKeys.add(theme.key)
    options.push({
      label: `${theme.name} (${theme.key})`,
      value: theme.key,
    })
  }
  const currentKey = props.workspace.default_theme_key
  if (currentKey && !knownKeys.has(currentKey)) {
    options.push({
      label: `${currentKey}（当前已配置）`,
      value: currentKey,
    })
  }
  return options
})

const isDirty = computed(() => {
  const normalizedName = form.name.trim()
  const normalizedDesc = form.description.trim() || null
  const normalizedTheme = form.defaultThemeKey === NO_DEFAULT_THEME_VALUE ? null : form.defaultThemeKey
  return (
    normalizedName !== props.workspace.name
    || normalizedDesc !== (props.workspace.description ?? null)
    || normalizedTheme !== (props.workspace.default_theme_key ?? null)
  )
})

/**
 * 将当前工作空间数据同步至本地编辑表单。
 */
function syncForm(): void {
  form.name = props.workspace.name
  form.description = props.workspace.description ?? ''
  form.defaultThemeKey = props.workspace.default_theme_key || NO_DEFAULT_THEME_VALUE
  errors.name = ''
}

/**
 * 为所有者加载当前工作空间的启用主题列表，用于配置默认主题。
 */
async function loadThemes(): Promise<void> {
  if (!isOwner.value || props.workspace.status !== 'active') return
  themesLoading.value = true
  try {
    const response = await listWorkspaceThemes(props.workspace.id, {
      page: 1,
      page_size: 100,
      status: 'active',
    })
    themes.value = response.items
  } catch {
    themes.value = []
  } finally {
    themesLoading.value = false
  }
}

/**
 * 复制工作空间编码到剪贴板。
 */
async function copyCode(): Promise<void> {
  try {
    await navigator.clipboard.writeText(props.workspace.code)
    Message.success('空间编码已复制。')
  } catch {
    Message.error('复制失败，请手动选中编码复制。')
  }
}

/**
 * 校验并提交工作空间基础信息与默认主题修改。
 */
async function handleSave(): Promise<void> {
  if (saving.value || !isOwner.value) return
  const name = form.name.trim()
  if (!name) {
    errors.name = '请输入工作空间名称'
    return
  }

  errors.name = ''
  saving.value = true
  try {
    const updated = await updateWorkspace(props.workspace.id, {
      name,
      description: form.description.trim() || null,
      default_theme_key: form.defaultThemeKey === NO_DEFAULT_THEME_VALUE ? null : form.defaultThemeKey,
    })
    window.dispatchEvent(new CustomEvent('workspace-list-updated'))
    Message.success('工作空间设置已保存。')
    emit('updated', updated)
  } catch (error) {
    Message.error(getErrorMessage(error, '保存工作空间设置失败。'))
  } finally {
    saving.value = false
  }
}

/**
 * 二次确认后归档当前工作空间。
 */
async function handleArchive(): Promise<void> {
  if (dangerBusy.value || !isOwner.value) return
  const confirmed = await createConfirm(
    `归档会暂停所有成员的访问，撤回未处理邀请并停止在途任务。确定归档「${props.workspace.name}」吗？`,
    '归档工作空间',
  )
  if (!confirmed) return

  dangerBusy.value = true
  try {
    await updateWorkspace(props.workspace.id, { status: 'archived' })
    window.dispatchEvent(new CustomEvent('workspace-list-updated'))
    Message.success('工作空间已归档。')
    emit('archived', props.workspace.id)
  } catch (error) {
    Message.error(getErrorMessage(error, '归档工作空间失败。'))
  } finally {
    dangerBusy.value = false
  }
}

/**
 * 二次确认后退出当前工作空间。
 */
async function handleLeave(): Promise<void> {
  if (dangerBusy.value || isOwner.value) return
  const confirmed = await createConfirm(
    '退出后将停止你的进行中任务，重新进入需要新的邀请。确定退出当前工作空间吗？',
    `退出「${props.workspace.name}」`,
  )
  if (!confirmed) return

  dangerBusy.value = true
  try {
    await membership.leave(props.workspace)
    window.dispatchEvent(new CustomEvent('workspace-list-updated'))
    Message.success('已退出工作空间。')
    emit('left', props.workspace.id)
  } catch (error) {
    Message.error(getErrorMessage(error, '退出工作空间失败。'))
  } finally {
    dangerBusy.value = false
  }
}

watch(
  () => [props.workspace.id, props.workspace.name, props.workspace.description, props.workspace.default_theme_key],
  () => syncForm(),
  { immediate: true },
)

watch(
  () => [props.workspace.id, isOwner.value],
  () => {
    void loadThemes()
  },
)

onMounted(() => {
  void loadThemes()
})
</script>
