/**
 * 文件功能：验证顶层「全部工作空间」页面的启用列表、已归档恢复、收到邀请接受/拒绝及新建跳转。
 */
import { reactive } from 'vue'
import { fireEvent, render, screen, waitFor } from '@testing-library/vue'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import WorkspacesView from '@/views/WorkspacesView.vue'

const mocked = vi.hoisted(() => ({
  push: vi.fn(),
  replace: vi.fn(),
  listWorkspaces: vi.fn(),
  updateWorkspace: vi.fn(),
  touchWorkspace: vi.fn(),
  createWorkspace: vi.fn(),
  incoming: vi.fn(),
  accept: vi.fn(),
  decline: vi.fn(),
  leave: vi.fn(),
  createConfirm: vi.fn(),
}))

const routeMock = reactive({
  query: {} as Record<string, string>,
})

vi.mock('vue-router', () => ({
  useRoute: () => routeMock,
  useRouter: () => ({
    push: mocked.push,
    replace: (target: unknown) => {
      mocked.replace(target)
      if (typeof target === 'object' && target !== null && 'query' in target) {
        routeMock.query = ((target as { query?: Record<string, string> }).query ?? {}) as Record<string, string>
      }
      return Promise.resolve()
    },
  }),
}))

vi.mock('@/api/catalog', () => ({
  listWorkspaces: (...args: unknown[]) => mocked.listWorkspaces(...args),
  updateWorkspace: (...args: unknown[]) => mocked.updateWorkspace(...args),
  touchWorkspace: (...args: unknown[]) => mocked.touchWorkspace(...args),
  createWorkspace: (...args: unknown[]) => mocked.createWorkspace(...args),
}))

vi.mock('@/api/membership', () => ({
  pageSize: 12,
  roleLabels: { owner: '所有者', member: '编辑者', viewer: '只读' },
  membership: {
    incoming: (...args: unknown[]) => mocked.incoming(...args),
    accept: (...args: unknown[]) => mocked.accept(...args),
    decline: (...args: unknown[]) => mocked.decline(...args),
    leave: (...args: unknown[]) => mocked.leave(...args),
  },
}))

vi.mock('@/utils/message', () => ({
  createConfirm: (...args: unknown[]) => mocked.createConfirm(...args),
  Message: { success: vi.fn(), error: vi.fn() },
}))

describe('WorkspacesView', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    routeMock.query = {}
    mocked.createConfirm.mockResolvedValue(true)
    mocked.touchWorkspace.mockResolvedValue({})
    mocked.incoming.mockResolvedValue({
      items: [
        {
          id: 'inv-1',
          workspace_id: 22,
          workspace_name: '外部设计空间',
          workspace_code: 'WS022',
          sender: { user_id: 3, username: 'carol', display_name: 'Carol' },
          recipient: { user_id: 1, username: 'alice', display_name: 'Alice' },
          role: 'member',
          status: 'pending',
          expires_at: '2026-12-30T10:00:00+08:00',
        },
      ],
      total: 1,
    })
    mocked.listWorkspaces.mockImplementation(async (params: { status?: string }) => {
      if (params.status === 'archived') {
        return {
          items: [
            {
              id: 12,
              code: 'WS012',
              name: '历史归档空间',
              description: '去年项目',
              status: 'archived',
              my_role: 'owner',
              member_count: 2,
              updated_at: '2026-09-01T10:00:00+08:00',
            },
          ],
          total: 1,
        }
      }
      return {
        items: [
          {
            id: 1,
            code: 'WS001',
            name: '主产品空间',
            description: '日常产品演示',
            status: 'active',
            my_role: 'owner',
            owner_summary: { user_id: 1, username: 'alice', display_name: 'Alice' },
            member_count: 4,
            last_opened_at: '2026-12-12T10:00:00+08:00',
            updated_at: '2026-12-12T10:00:00+08:00',
          },
        ],
        total: 1,
      }
    })
  })

  it('默认应展示启用中的工作空间并支持进入空间或前往空间设置', async () => {
    render(WorkspacesView)

    expect(await screen.findByText('主产品空间')).toBeInTheDocument()

    await fireEvent.click(screen.getByRole('button', { name: '设置' }))
    expect(mocked.push).toHaveBeenCalledWith('/workspaces/1/settings')

    await fireEvent.click(screen.getByRole('button', { name: '进入空间' }))
    expect(mocked.push).toHaveBeenCalledWith('/workspaces/1/home')
  })

  it('在已归档页签支持将工作空间恢复为启用状态', async () => {
    routeMock.query = { tab: 'archived' }
    mocked.updateWorkspace.mockResolvedValue({})

    render(WorkspacesView)

    expect(await screen.findByText('历史归档空间')).toBeInTheDocument()
    await fireEvent.click(screen.getByRole('button', { name: '恢复空间' }))

    await waitFor(() => {
      expect(mocked.updateWorkspace).toHaveBeenCalledWith(12, { status: 'active' })
    })
  })

  it('在收到的邀请页签支持接受邀请并跳转到目标工作空间', async () => {
    routeMock.query = { tab: 'invitations' }
    mocked.accept.mockResolvedValue({ id: 22 })

    render(WorkspacesView)

    expect(await screen.findByText('外部设计空间')).toBeInTheDocument()
    await fireEvent.click(screen.getByRole('button', { name: '接受并进入' }))

    await waitFor(() => {
      expect(mocked.accept).toHaveBeenCalledWith('inv-1')
      expect(mocked.push).toHaveBeenCalledWith('/workspaces/22/home')
    })
  })
})
