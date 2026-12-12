/** 文件功能：验证仓库配置提示、策略输入、二次确认和备份任务操作。 */
import { fireEvent, render, screen, waitFor } from '@testing-library/vue'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { beforeEach, expect, it, vi } from 'vitest'
import AdminBackupsView from './AdminBackupsView.vue'
import { createConfirm } from '@/utils/message'
import { fetchBackups, runBackup, saveBackupPolicy } from '@/api/adminBackups'

vi.mock('@/utils/message', () => ({ createConfirm: vi.fn(), Message: { success: vi.fn(), error: vi.fn() } }))
vi.mock('@/api/adminBackups', () => ({
  fetchBackups: vi.fn(), saveBackupPolicy: vi.fn(), runBackup: vi.fn(), backupSize: String,
}))

/** 每个用例隔离轮询缓存。 */
function mount() {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(AdminBackupsView, { global: { plugins: [[VueQueryPlugin, { queryClient }]] } })
}

beforeEach(() => {
  vi.clearAllMocks()
  vi.mocked(fetchBackups).mockResolvedValue({
    available: true, timezone: 'Asia/Shanghai', jobs: [], snapshots: [],
    policy: { enabled: false, time: '03:00', daily: 7, weekly: 4, monthly: 6, screenshots: true, builds: true },
  })
})

it('未配置仓库时显示部署引导并禁用写入', async () => {
  vi.mocked(fetchBackups).mockResolvedValue({ available: false, timezone: 'Asia/Shanghai', notice: '请检查挂载' })
  mount()
  await screen.findByText('请检查挂载')
  expect(screen.getByRole('button', { name: '立即备份' }).hasAttribute('disabled')).toBe(true)
})

it('取消确认不创建任务，确认后只发起一次备份', async () => {
  mount()
  await screen.findByText('备份策略')
  const button = screen.getByRole('button', { name: '立即备份' })
  vi.mocked(createConfirm).mockResolvedValueOnce(false).mockResolvedValueOnce(true)
  await fireEvent.click(button)
  expect(runBackup).not.toHaveBeenCalled()
  await fireEvent.click(button)
  await waitFor(() => expect(runBackup).toHaveBeenCalledTimes(1))
})

it('保留份数提交为数字', async () => {
  mount()
  const input = await screen.findByLabelText('每日保留（份）')
  await fireEvent.update(input, '12')
  await fireEvent.click(screen.getByRole('button', { name: '保存策略' }))
  await waitFor(() => expect(saveBackupPolicy).toHaveBeenCalledWith(expect.objectContaining({ daily: 12 })))
})
