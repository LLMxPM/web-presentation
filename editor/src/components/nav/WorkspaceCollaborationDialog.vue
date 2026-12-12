<!-- 文件功能：工作空间邀请收件箱、成员管理、所有权移交及审计历史。 -->
<template>
  <UiDialog :open="open" :title="space ? space.name + ' · 空间协作' : '收到的邀请'" size="standard"
    @update:open="emit('update:open', $event)">
    <div class="flex min-h-0 flex-1 flex-col gap-3 text-sm">
      <div v-if="space" class="flex flex-wrap items-center gap-2">
        <span class="mr-auto text-xs text-text-muted">{{ space.code }} · {{ roleLabels[space.my_role || ''] }}</span>
        <UiButton v-for="tab in tabs" :key="tab.key" size="sm" :variant="view === tab.key ? 'primary' : 'ghost'"
          @click="switchTab(tab.key)">{{ tab.label }}</UiButton>
      </div>
      <form v-if="space && view === 'sent' && space.collaboration_enabled" class="flex flex-col gap-2" @submit.prevent="invite">
        <div class="flex flex-wrap items-center gap-2">
          <div class="min-w-40 flex-1"><UiInput v-model="username" placeholder="输入完整用户名" aria-label="完整用户名" /></div>
          <UiSelect v-model="role" :options="roleOptions" aria-label="邀请角色" />
          <UiButton type="submit" :loading="busy" :disabled="!username.trim()">{{ target ? '发送邀请' : '核对账号' }}</UiButton>
        </div>
        <p v-if="target" class="rounded-md bg-surface-selected p-2">
          {{ target.display_name }} · @{{ target.username }} · #{{ target.user_id }} 将以{{ roleLabels[role] }}身份加入
        </p>
        <p class="text-xs text-text-muted">成员可读取现有和将来的全部内容，包括未挂项目的页面、源码、历史版本和组件草稿。编辑者可修改、导出，也可用自己的 AI 配置处理空间内容。</p>
      </form>
      <p v-if="space && owner && !space.collaboration_enabled" class="text-xs text-text-muted">当前部署已关闭新增授权。仍可撤回邀请或移除成员。</p>
      <p v-if="!space" class="text-xs text-text-muted">接受邀请后，你授权访问所有空间的个人令牌也可按当前角色和令牌范围访问新空间。</p>
      <div class="min-h-0 flex-1 overflow-y-auto">
        <p v-if="error" role="alert" class="py-4 text-danger">{{ error }} <UiButton size="sm" variant="ghost" @click="load">重试</UiButton></p>
        <p v-else-if="loading || !total" class="py-8 text-center text-text-muted">{{ loading ? '加载中…' : '暂无记录' }}</p>
        <template v-else>
          <div v-for="m in members" :key="m.user_id" class="flex flex-wrap items-center gap-2 border-b border-border py-3">
            <div class="min-w-36 flex-1 break-all">
              <strong>{{ m.display_name }}</strong> · {{ roleLabels[m.role] }}{{ m.enabled === false ? '（停用）' : '' }}
              <p class="text-xs text-text-muted">@{{ m.username }} · #{{ m.user_id }}</p>
            </div>
            <template v-if="owner && space && m.role !== 'owner'">
              <UiButton v-if="m.role === 'member' || space.collaboration_enabled && m.enabled" variant="ghost" size="sm"
                :disabled="busy" @click="modify(m, 'role')">{{ m.role === 'member' ? '改为只读' : '设为编辑者' }}</UiButton>
              <UiButton v-if="m.role === 'member' && m.enabled && space.collaboration_enabled" variant="ghost" size="sm"
                :disabled="busy" @click="modify(m, 'transfer')">移交所有权</UiButton>
              <UiButton size="sm" variant="ghost" :disabled="busy" @click="modify(m, 'remove')">移除</UiButton>
            </template>
          </div>
          <div v-for="inviteItem in invitations" :key="inviteItem.id" class="flex flex-wrap items-center gap-2 border-b border-border py-3">
            <div class="min-w-40 flex-1 break-all">
              <strong>{{ space ? '@' + inviteItem.recipient.username : inviteItem.workspace_name }}</strong> · {{ roleLabels[inviteItem.role] }}
              <p v-if="!space" class="text-xs text-text-muted">{{ inviteItem.workspace_code }} · @{{ inviteItem.sender.username }} 邀请</p>
              <p class="text-xs text-text-muted">{{ formatDateTime(inviteItem.expires_at) }} 到期</p>
            </div>
            <UiButton size="sm" variant="ghost" :disabled="busy" @click="resolve(inviteItem, false)">{{ space ? '撤回' : '拒绝' }}</UiButton>
            <UiButton v-if="!space" size="sm" :disabled="busy" @click="resolve(inviteItem, true)">接受并进入</UiButton>
          </div>
          <div v-for="event in events" :key="event.id" class="border-b border-border py-3">
            #{{ event.actor_id }} · {{ actions[event.action] || event.action }} · #{{ event.target_id }}
            {{ event.after_role ? roleLabels[event.after_role] : '' }}
            <p class="text-xs text-text-muted">{{ formatDateTime(event.created_at) }} {{ event.reason }}</p>
          </div>
        </template>
      </div>
      <div v-if="total > pageSize" class="flex items-center justify-end gap-2">
        <UiButton variant="ghost" size="sm" :disabled="page === 1" @click="page--; load()">上一页</UiButton>
        {{ page }} / {{ Math.ceil(total / pageSize) }}
        <UiButton variant="ghost" size="sm" :disabled="page * pageSize >= total" @click="page++; load()">下一页</UiButton>
      </div>
    </div>
    <template #footer>
      <UiButton v-if="space && !owner" variant="ghost" :disabled="busy" @click="leave">退出空间</UiButton>
      <UiButton variant="secondary" @click="emit('update:open', false)">关闭</UiButton>
    </template>
  </UiDialog>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { membership, pageSize, roleLabels, type AssignableRole } from '@/api/membership'
import { getErrorMessage } from '@/api/http'
import type { WorkspaceItem } from '@/types/api'
import type { Person, MemberItem, EventItem, InvitationItem } from '@/types/api.generated'
import { UiButton, UiDialog, UiInput, UiSelect } from '@/components/ui'
import { createConfirm, Message } from '@/utils/message'
import { formatDateTime } from '@/utils/format'
import { buildWorkspaceHomePath } from '@/utils/workspace-routes'

const props = defineProps<{ open: boolean; space?: WorkspaceItem | null }>()
const emit = defineEmits<{ 'update:open': [boolean] }>()
const router = useRouter()
const owner = computed(() => props.space?.my_role === 'owner')
const tabs = computed(() => [{ key: 'members', label: '成员' }, ...(owner.value
  ? [{ key: 'sent', label: '邀请' }, { key: 'events', label: '变更记录' }] : [])])
const roleOptions = [{ label: '只读', value: 'viewer' }, { label: '编辑者', value: 'member' }]
const actions: Record<string, string> = { invite: '邀请', accepted: '接受', declined: '拒绝', revoked: '撤回',
  leave: '退出', remove: '移除', role: '变更角色', transfer: '移交', recover: '应急交接',
  owner_removed: '移除旧所有者', owner_demoted: '原所有者转为编辑者' }
const view = ref('members')
const username = ref('')
const role = ref<AssignableRole>('viewer')
const target = ref<Person>()
const members = ref<MemberItem[]>([])
const invitations = ref<InvitationItem[]>([])
const events = ref<EventItem[]>([])
const page = ref(1)
const total = ref(0)
const error = ref('')
const loading = ref(false)
const busy = ref(false)
let generation = 0
watch(username, () => { target.value = undefined }, { flush: 'sync' })
watch(() => [props.open, props.space?.id, props.space?.my_role], () => {
  generation++
  username.value = ''
  role.value = 'viewer'
  if (props.open) switchTab(props.space ? 'members' : 'inbox')
}, { immediate: true })

/** 只把当前空间和当前页的结果放进弹窗。 */
async function load() {
  const current = ++generation
  const id = props.space?.id
  loading.value = true
  error.value = ''
  members.value = []
  invitations.value = []
  events.value = []
  try {
    const result = await (!id ? membership.incoming(page.value) : view.value === 'sent'
      ? membership.outgoing(id, page.value) : view.value === 'events' ? membership.events(id, page.value) : membership.members(id, page.value))
    if (current !== generation) return
    total.value = result.total
    if (!result.items.length && page.value > 1) { page.value--; void load(); return }
    if (view.value === 'members') members.value = result.items as MemberItem[]
    else if (view.value === 'events') events.value = result.items as EventItem[]
    else invitations.value = result.items as InvitationItem[]
  } catch (cause) {
    if (current === generation) error.value = getErrorMessage(cause)
  } finally {
    if (current === generation) loading.value = false
  }
}

/** 切换列表后从第一页开始。 */
function switchTab(next: string) {
  view.value = next
  page.value = 1
  void load()
}

/** 串行处理成员命令，冲突后只刷新目录，不自动重试。 */
async function run(operation: () => Promise<unknown>, success: string, path?: string) {
  if (busy.value) return
  busy.value = true
  try {
    await operation()
    Message.success(success)
    username.value = ''
    window.dispatchEvent(new Event('workspace-list-updated'))
    if (path) {
      emit('update:open', false)
      await router.replace(path)
    } else await load()
  } catch (cause) {
    Message.error(getErrorMessage(cause))
    await load()
  } finally {
    busy.value = false
  }
}

/** 账号核对与发送分两步，输入变化时丢弃上一次核对结果。 */
async function invite() {
  if (!props.space || busy.value || !username.value.trim()) return
  const id = props.space.id
  const account = username.value.trim()
  const person = target.value
  if (person) return run(() => membership.invite(id, person, role.value), '邀请已发送')
  busy.value = true
  try {
    const result = await membership.lookup(id, account)
    if (account === username.value.trim() && props.space?.id === id) target.value = result
  } catch (cause) { Message.error(getErrorMessage(cause)) }
  finally { busy.value = false }
}

/** 确认后使用当前列表中的双方版本，防止操作过期成员。 */
async function modify(member: MemberItem, action: 'remove' | 'transfer' | 'role') {
  const space = props.space
  if (!space) return
  const next = member.role === 'member' ? 'viewer' : 'member'
  const text = action === 'transfer' ? '移交后你将成为编辑者，未处理的邀请会撤回。'
    : action === 'remove' ? '移除后该成员将失去全部空间访问权。' : `将其设为${roleLabels[next]}。`
  if (!await createConfirm(`${space.name} · @${member.username}（#${member.user_id}）${text}该成员的进行中任务将停止。`, '确认变更成员')) return
  if (action === 'transfer') return run(() => membership.transfer(space, member), '所有权已移交', buildWorkspaceHomePath(space.id))
  if (action === 'remove') return run(() => membership.remove(space.id, member), '成员已移除')
  return run(() => membership.change(space.id, member, next), '角色已更新')
}

/** 接受邀请后进入对应空间，拒绝和撤回仅刷新列表。 */
async function resolve(item: InvitationItem, accept: boolean) {
  const id = props.space?.id
  if (accept) return run(() => membership.accept(item.id), '已加入工作空间', buildWorkspaceHomePath(item.workspace_id))
  if (!await createConfirm(id ? '确定撤回此邀请？' : '确定拒绝此邀请？', item.workspace_name)) return
  return run(() => id ? membership.withdraw(id, item.id) : membership.decline(item.id), '邀请已处理')
}

/** 主动退出后回到工作空间入口。 */
async function leave() {
  const space = props.space
  if (space && await createConfirm('退出后将停止你的任务，重新进入需要新的邀请。', `退出${space.name}`)) {
    await run(() => membership.leave(space), '已退出工作空间', '/')
  }
}
</script>
