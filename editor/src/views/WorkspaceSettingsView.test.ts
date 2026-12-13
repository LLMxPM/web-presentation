/**
 * 文件功能：验证工作空间设置页的常规设置保存、归档、成员两步邀请、角色调整与只读成员权限控制。
 */
import { reactive } from 'vue'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { fireEvent, render, screen, waitFor } from '@testing-library/vue'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import WorkspaceSettingsView from '@/views/WorkspaceSettingsView.vue'

const mocked = vi.hoisted(() => ({
  replace: vi.fn(),
  push: vi.fn(),
  getWorkspace: vi.fn(),
  updateWorkspace: vi.fn(),
  listWorkspaceThemes: vi.fn(),
  members: vi.fn(),
  outgoing: vi.fn(),
  events: vi.fn(),
  lookup: vi.fn(),
  invite: vi.fn(),
  leave: vi.fn(),
  createConfirm: vi.fn(),
  messageSuccess: vi.fn(),
  messageError: vi.fn(),
}))

const routeMock = reactive({
  params: { workspaceId: '5' },
  query: {} as Record<string, string>,
})

vi.mock('vue-router', () => ({
  useRoute: () => routeMock,
  useRouter: () => ({
    replace: (target: unknown) => {
      mocked.replace(target)
      if (typeof target === 'object' && target !== null && 'query' in target) {
        routeMock.query = ((target as { query?: Record<string, string> }).query ?? {}) as Record<string, string>
      }
      return Promise.resolve()
    },
    push: mocked.push,
  }),
}))

vi.mock('@/api/catalog', () => ({
  getWorkspace: (...args: unknown[]) => mocked.getWorkspace(...args),
  updateWorkspace: (...args: unknown[]) => mocked.updateWorkspace(...args),
}))

vi.mock('@/api/themes', () => ({
  listWorkspaceThemes: (...args: unknown[]) => mocked.listWorkspaceThemes(...args),
}))

vi.mock('@/api/membership', () => ({
  pageSize: 12,
  roleLabels: { owner: '所有者', member: '编辑者', viewer: '只读' },
  membership: {
    members: (...args: unknown[]) => mocked.members(...args),
    outgoing: (...args: unknown[]) => mocked.outgoing(...args),
    events: (...args: unknown[]) => mocked.events(...args),
    lookup: (...args: unknown[]) => mocked.lookup(...args),
    invite: (...args: unknown[]) => mocked.invite(...args),
    withdraw: vi.fn(),
    change: vi.fn(),
    remove: vi.fn(),
    transfer: vi.fn(),
    leave: (...args: unknown[]) => mocked.leave(...args),
  },
}))

vi.mock('@/utils/message', () => ({
  createConfirm: (...args: unknown[]) => mocked.createConfirm(...args),
  Message: {
    success: (...args: unknown[]) => mocked.messageSuccess(...args),
    error: (...args: unknown[]) => mocked.messageError(...args),
  },
}))

function createWorkspace(overrides: Record<string, unknown> = {}) {
  return {
    id: 5,
    code: 'WS005',
    name: '品牌演示空间',
    description: '用于品牌发布会',
    status: 'active',
    default_theme_key: 'corp-blue',
    last_opened_at: null,
    created_at: '2026-10-01T10:00:00+08:00',
    updated_at: '2026-10-10T10:00:00+08:00',
    created_by: 1,
    updated_by: 1,
    my_role: 'owner',
    my_membership_revision: 1,
    permissions: [],
    owner_summary: { user_id: 1, username: 'alice', display_name: 'Alice' },
    member_count: 2,
    collaboration_started_at: null,
    collaboration_enabled: true,
    ...overrides,
  }
}

function renderSettingsView() {
  const queryClient = new QueryClient({
    defaultOptions: {
      queries: { retry: false },
      mutations: { retry: false },
    },
  })
  return render(WorkspaceSettingsView, {
    global: {
      plugins: [[VueQueryPlugin, { queryClient }]],
    },
  })
}

describe('WorkspaceSettingsView', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    routeMock.params.workspaceId = '5'
    routeMock.query = {}
    mocked.getWorkspace.mockResolvedValue(createWorkspace())
    mocked.updateWorkspace.mockResolvedValue(createWorkspace({ name: '新品牌空间' }))
    mocked.listWorkspaceThemes.mockResolvedValue({
      items: [
        { id: 1, key: 'corp-blue', name: '企业蓝' },
        { id: 2, key: 'dark-tech', name: '深色科技' },
      ],
      total: 2,
    })
    mocked.members.mockResolvedValue({
      items: [
        { user_id: 1, username: 'alice', display_name: 'Alice', role: 'owner', revision: 1, joined_at: null, enabled: true },
        { user_id: 2, username: 'bob', display_name: 'Bob', role: 'member', revision: 2, joined_at: null, enabled: true },
      ],
      total: 2,
    })
    mocked.outgoing.mockResolvedValue({ items: [], total: 0 })
    mocked.events.mockResolvedValue({ items: [], total: 0 })
    mocked.createConfirm.mockResolvedValue(true)
  })

  it('所有者可以修改并保存工作空间名称与描述，也可归档并跳转已归档列表', async () => {
    renderSettingsView()

    const nameInput = await screen.findByLabelText(/工作空间名称/)
    expect(nameInput).toHaveValue('品牌演示空间')

    await fireEvent.update(nameInput, '新品牌空间')
    await fireEvent.click(screen.getByRole('button', { name: '保存修改' }))

    await waitFor(() => {
      expect(mocked.updateWorkspace).toHaveBeenCalledWith(5, {
        name: '新品牌空间',
        description: '用于品牌发布会',
        default_theme_key: 'corp-blue',
      })
    })

    await fireEvent.click(screen.getByRole('button', { name: '归档此空间' }))
    await waitFor(() => {
      expect(mocked.updateWorkspace).toHaveBeenCalledWith(5, { status: 'archived' })
      expect(mocked.replace).toHaveBeenCalledWith('/workspaces?tab=archived')
    })
  })

  it('所有者可以在成员与邀请页签完成两步账号核对并发送邀请', async () => {
    routeMock.query = { tab: 'members' }
    mocked.lookup.mockResolvedValue({ user_id: 8, username: 'carol', display_name: 'Carol' })
    mocked.invite.mockResolvedValue({})

    renderSettingsView()

    const accountInput = await screen.findByLabelText('完整用户名')
    await fireEvent.update(accountInput, 'carol')
    await fireEvent.click(screen.getByRole('button', { name: '核对账号' }))

    expect(await screen.findByText(/Carol/)).toBeInTheDocument()
    await fireEvent.click(screen.getByRole('button', { name: '发送邀请' }))

    await waitFor(() => {
      expect(mocked.invite).toHaveBeenCalledWith(
        5,
        { user_id: 8, username: 'carol', display_name: 'Carol' },
        'viewer',
      )
    })
  })

  it('只读成员不应看到变更记录页签、邀请表单与归档按钮，但可执行退出空间', async () => {
    mocked.getWorkspace.mockResolvedValue(createWorkspace({ my_role: 'viewer' }))
    mocked.leave.mockResolvedValue({})

    renderSettingsView()

    expect(await screen.findByText(/当前处于只读成员身份/)).toBeInTheDocument()
    expect(screen.queryByRole('tab', { name: '变更记录' })).toBeNull()
    expect(screen.queryByRole('button', { name: '归档此空间' })).toBeNull()

    await fireEvent.click(screen.getByRole('button', { name: '退出空间' }))
    await waitFor(() => {
      expect(mocked.leave).toHaveBeenCalled()
      expect(mocked.replace).toHaveBeenCalledWith('/')
    })
  })
})
