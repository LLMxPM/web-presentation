/**
 * 文件功能：验证顶部工作空间快速切换器的筛选、切换、无内联归档、待处理邀请提示及全局管理跳转。
 */
import { fireEvent, render, screen, waitFor } from '@testing-library/vue'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import WorkspaceSwitcher from '@/components/nav/WorkspaceSwitcher.vue'

const mocked = vi.hoisted(() => ({
  push: vi.fn(),
  route: {
    params: { workspaceId: '1' },
    fullPath: '/workspaces/1/home',
  },
  listWorkspaces: vi.fn(),
  touchWorkspace: vi.fn(),
  createWorkspace: vi.fn(),
  incoming: vi.fn(),
}))

vi.mock('vue-router', () => ({
  useRoute: () => mocked.route,
  useRouter: () => ({ push: mocked.push }),
}))

vi.mock('@/api/catalog', () => ({
  listWorkspaces: (...args: unknown[]) => mocked.listWorkspaces(...args),
  touchWorkspace: (...args: unknown[]) => mocked.touchWorkspace(...args),
  createWorkspace: (...args: unknown[]) => mocked.createWorkspace(...args),
}))

vi.mock('@/api/membership', () => ({
  roleLabels: { owner: '所有者', member: '编辑者', viewer: '只读' },
  membership: {
    incoming: (...args: unknown[]) => mocked.incoming(...args),
  },
}))

vi.mock('@/utils/message', () => ({
  Message: { success: vi.fn(), error: vi.fn() },
}))

vi.mock('@/utils/client-logger', () => ({
  reportClientError: vi.fn(),
}))

const activeWorkspaces = [
  {
    id: 1,
    code: 'WS001',
    name: '产品空间',
    description: null,
    status: 'active',
    my_role: 'owner',
    owner_summary: { user_id: 1, username: 'alice', display_name: 'Alice' },
    member_count: 3,
  },
  {
    id: 2,
    code: 'WS002',
    name: '市场协作空间',
    description: null,
    status: 'active',
    my_role: 'member',
    owner_summary: { user_id: 2, username: 'bob', display_name: 'Bob' },
    member_count: 5,
  },
]

describe('WorkspaceSwitcher', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    mocked.listWorkspaces.mockResolvedValue({
      items: activeWorkspaces,
      total: activeWorkspaces.length,
    })
    mocked.touchWorkspace.mockResolvedValue(activeWorkspaces[1])
    mocked.incoming.mockResolvedValue({ items: [], total: 0 })
  })

  it('应展示当前空间并支持展开后切换空间且不包含内联归档按钮', async () => {
    render(WorkspaceSwitcher)

    const trigger = await screen.findByTestId('workspace-switcher-trigger')
    await waitFor(() => {
      expect(trigger).toHaveTextContent('产品空间')
    })
    expect(screen.getByTestId('workspace-switcher-role-badge')).toHaveTextContent('所有者')

    await fireEvent.click(trigger)

    expect(await screen.findByText('市场协作空间')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: '归档工作空间' })).toBeNull()
    expect(screen.queryByRole('button', { name: '查看已归档' })).toBeNull()

    await fireEvent.click(screen.getByText('市场协作空间'))
    expect(mocked.touchWorkspace).toHaveBeenCalledWith(2)
    expect(mocked.push).toHaveBeenCalledWith({ path: '/workspaces/2/home' })
  })

  it('存在待处理邀请时应在触发器和下拉底部展示邀请提醒，并跳转到全部空间收件箱', async () => {
    mocked.incoming.mockResolvedValue({ items: [], total: 3 })
    render(WorkspaceSwitcher)

    expect(await screen.findByTestId('workspace-switcher-invite-badge')).toHaveTextContent('3')

    await fireEvent.click(screen.getByTestId('workspace-switcher-trigger'))
    const inviteEntry = await screen.findByTestId('workspace-switcher-invitations')
    await fireEvent.click(inviteEntry)

    expect(mocked.push).toHaveBeenCalledWith('/workspaces?tab=invitations&returnTo=%2Fworkspaces%2F1%2Fhome')
  })

  it('点击管理全部工作空间应携带返回来源跳转到 /workspaces', async () => {
    render(WorkspaceSwitcher)

    await fireEvent.click(await screen.findByTestId('workspace-switcher-trigger'))
    await fireEvent.click(await screen.findByTestId('workspace-switcher-manage-all'))

    expect(mocked.push).toHaveBeenCalledWith('/workspaces?returnTo=%2Fworkspaces%2F1%2Fhome')
  })

  it('通过底部新建入口创建工作空间后应跳转到新空间首页', async () => {
    mocked.createWorkspace.mockResolvedValue({ id: 9, name: '新研发空间' })
    render(WorkspaceSwitcher)

    await fireEvent.click(await screen.findByTestId('workspace-switcher-trigger'))
    await fireEvent.click(await screen.findByRole('button', { name: '新建工作空间' }))
    await fireEvent.update(screen.getByLabelText(/工作空间名称/), '新研发空间')
    await fireEvent.click(screen.getByRole('button', { name: '创建并进入' }))

    await waitFor(() => {
      expect(mocked.createWorkspace).toHaveBeenCalledWith({
        name: '新研发空间',
        description: null,
        status: 'active',
      })
      expect(mocked.push).toHaveBeenCalledWith({ path: '/workspaces/9/home' })
    })
  })
})
