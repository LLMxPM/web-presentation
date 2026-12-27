/** 文件功能：验证仓库配置提示、策略输入、二次确认和备份任务操作。 */
import { fireEvent, render, screen, waitFor } from '@testing-library/vue'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import AdminBackupsView from './AdminBackupsView.vue'
import { createConfirm } from '@/utils/message'
import { restoreStatus, restoreAction } from '@/api/backupRestore'
import { abandonBackupRecord, rebindBackupStorage, downloadBackupKey, enableBackup, fetchBackups, prepareBackup, runBackup, saveBackupPolicy } from '@/api/adminBackups'

vi.mock('@/utils/message', () => ({ createConfirm: vi.fn(), Message: { success: vi.fn(), error: vi.fn() } }))
vi.mock('@/api/backupRestore', () => ({ restoreStatus: vi.fn(), restoreAction: vi.fn() }))
vi.mock('@/api/adminBackups', () => ({
  abandonBackupRecord: vi.fn(), rebindBackupStorage: vi.fn(),
  fetchBackups: vi.fn(), saveBackupPolicy: vi.fn(), runBackup: vi.fn(), backupSize: String,
  prepareBackup: vi.fn(), downloadBackupKey: vi.fn(), enableBackup: vi.fn(),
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

afterEach(() => { vi.unstubAllEnvs() })

it('刷新后找回预检，创建副本不会自动切换，启用时要再次输入密码', async () => {
  const checked = {
    id: 'e'.repeat(32), state: 'checked' as const, size: 0, can_activate: true,
    expires_at: '2027-01-01T12:00:00Z', confirmation: 'bound',
  }
  vi.mocked(fetchBackups).mockResolvedValue({ available: false, timezone: 'UTC', restore_session_id: checked.id })
  vi.mocked(restoreStatus).mockResolvedValue(checked)
  vi.mocked(restoreAction).mockResolvedValueOnce({ ...checked, state: 'ready' })
  mount()
  await fireEvent.click(await screen.findByRole('button', { name: '查看恢复进度' }))
  const password = await screen.findByLabelText('当前管理员密码') as HTMLInputElement
  await fireEvent.update(password, 'current')
  await fireEvent.click(screen.getByRole('button', { name: '恢复到新副本' }))
  const activate = await screen.findByRole('button', { name: '确认切换并重启' })
  expect(restoreAction).toHaveBeenCalledTimes(1)
  expect(restoreAction).toHaveBeenCalledWith(checked, 'execute', 'current')
  expect(activate.hasAttribute('disabled')).toBe(true)
  expect(password.value).toBe('')
})

it('接管历史目录必须显式勾选，确认后固定所选目录', async () => {
  const checked = {
    id: 'e'.repeat(32), state: 'checked' as const, size: 0, can_activate: true,
    expires_at: '2027-01-01T12:00:00Z', confirmation: 'bound', historical_target: '原实例 1234',
  }
  vi.mocked(fetchBackups).mockResolvedValue({ available: false, timezone: 'UTC', restore_session_id: checked.id })
  vi.mocked(restoreStatus).mockResolvedValue(checked)
  vi.mocked(restoreAction).mockResolvedValueOnce({ ...checked, state: 'ready', use_historical: true })
  mount()
  await fireEvent.click(await screen.findByRole('button', { name: '查看恢复进度' }))
  const password = await screen.findByLabelText('当前管理员密码') as HTMLInputElement
  const option = screen.getByRole('checkbox', { name: /原实例 1234/ })
  expect(option.getAttribute('aria-checked')).not.toBe('true')
  await fireEvent.click(option)
  await fireEvent.update(password, 'current')
  await fireEvent.click(screen.getByRole('button', { name: '恢复到新副本' }))
  const activate = await screen.findByRole('button', { name: '确认切换并重启' })
  expect(restoreAction).toHaveBeenCalledTimes(1)
  expect(restoreAction).toHaveBeenCalledWith(checked, 'execute', 'current', true)
  expect(activate.hasAttribute('disabled')).toBe(true)
  expect(password.value).toBe('')
})

it('未配置仓库时显示部署引导并禁用写入', async () => {
  vi.mocked(fetchBackups).mockResolvedValue({ available: false, timezone: 'Asia/Shanghai', notice: '请检查挂载' })
  mount()
  await screen.findByText('请检查挂载')
  expect(screen.queryByRole('button', { name: '立即备份' })).toBeNull()
})

it('首次开启要先确认密钥，密码用后清空，首次策略只随任务提交', async () => {
  vi.stubEnv('VITE_API_BASE_URL', 'http://nas.test/api')
  const initial = { available: false, state: 'not_initialized' as const, timezone: 'Asia/Shanghai' }
  const pending = { ...initial, state: 'key_pending' as const, setup_id: 'a'.repeat(32),
    policy: { time: '03:00', daily: 7, weekly: 4, monthly: 6, screenshots: true, builds: true } }
  vi.mocked(fetchBackups).mockResolvedValueOnce(initial).mockResolvedValue(pending)
  vi.mocked(prepareBackup).mockResolvedValue(pending)
  mount()
  await fireEvent.click(await screen.findByRole('button', { name: '开始设置' }))
  expect(prepareBackup).toHaveBeenCalledWith('initialize')
  const start = await screen.findByRole('button', { name: '立即备份并开启计划' })
  expect(start.hasAttribute('disabled')).toBe(true)
  const password = screen.getByLabelText('当前管理员密码') as HTMLInputElement
  expect(screen.getByText(/当前使用 HTTP/)).toBeTruthy()
  await fireEvent.update(password, 'test-password')
  await fireEvent.click(screen.getByRole('button', { name: '下载恢复密钥' }))
  await waitFor(() => expect(password.value).toBe(''))
  expect(downloadBackupKey).toHaveBeenCalledWith('test-password')
  await fireEvent.click(screen.getByText('我已单独保存恢复密钥'))
  await fireEvent.update(screen.getByLabelText('每日执行时间'), '04:25')
  await fireEvent.click(start)
  await waitFor(() => expect(enableBackup).toHaveBeenCalledWith({
    setup_id: pending.setup_id, key_saved: true, policy: { ...pending.policy, enabled: true, time: '04:25' },
  }))
  expect(saveBackupPolicy).not.toHaveBeenCalled()
})

it('首次备份复检只展示本次结果，带时间的历史失败可展开且不会自动重试', async () => {
  const pending = {
    available: false, state: 'key_pending' as const, timezone: 'Asia/Shanghai', setup_id: 'a'.repeat(32),
    jobs: [{
      id: 'b'.repeat(32), action: 'create' as const, status: 'failed' as const, operator: '1',
      started_at: '2026-12-18T11:54:46Z', snapshot_id: 'c'.repeat(32), message: '找不到 pg_dump',
    }],
  }
  vi.mocked(fetchBackups).mockResolvedValue(pending)
  vi.mocked(prepareBackup).mockResolvedValueOnce({ ...pending, notice: 'pg_dump 16.16 可用。' })
  mount()
  const history = (await screen.findByText(/上次备份失败.*2026/)).closest('details')!
  expect(history.open).toBe(true)
  await fireEvent.click(screen.getByRole('button', { name: '重新检测' }))
  await screen.findByText(/pg_dump 16.16 可用。本次检测未执行备份/)
  expect(history.open).toBe(false)
  expect(history.textContent).toContain('找不到 pg_dump')
  expect(enableBackup).not.toHaveBeenCalled()
  expect(screen.getByRole('button', { name: '立即备份并开启计划' }).hasAttribute('disabled')).toBe(true)
})

it('密钥不匹配时只能检测，不能创建、下载或覆盖', async () => {
  vi.mocked(fetchBackups).mockResolvedValue({ available: false, state: 'key_mismatch', timezone: 'UTC' })
  mount()
  await screen.findByText('无法解锁备份仓库')
  await fireEvent.click(screen.getByRole('button', { name: '从文件恢复' }))
  expect(await screen.findByLabelText('加密备份包')).toBeTruthy()
  expect(screen.getByLabelText('原恢复密钥')).toBeTruthy()
  await fireEvent.click(screen.getByRole('button', { name: '关闭' }))
  expect(screen.queryByText('开始设置')).toBeNull()
  expect(screen.queryByText('下载恢复密钥')).toBeNull()
  await fireEvent.click(screen.getByRole('button', { name: '重新检测' }))
  expect(prepareBackup).toHaveBeenCalledWith('check')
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

it('单独创建轻量回滚点不改自动计划，确认文案明确不含文件', async () => {
  mount()
  vi.mocked(createConfirm).mockResolvedValueOnce(true)
  await fireEvent.click(await screen.findByRole('button', { name: '创建轻量回滚点' }))
  expect(createConfirm).toHaveBeenCalledWith(expect.stringContaining('不复制对象文件'), '立即备份')
  await waitFor(() => expect(runBackup).toHaveBeenCalledWith('create', undefined, 'lightweight'))
  expect(saveBackupPolicy).not.toHaveBeenCalled()
})

it('轻量恢复后重新接入需要独立输入密码', async () => {
  vi.mocked(fetchBackups).mockResolvedValue({ available: true, timezone: 'UTC', can_rebind: true, jobs: [] })
  mount()
  await fireEvent.click(await screen.findByRole('button', { name: '重新接入存储' }))
  const submit = await screen.findByRole('button', { name: '确认接入' })
  expect(submit.hasAttribute('disabled')).toBe(true)
  await fireEvent.update(screen.getByLabelText('当前管理员密码'), 'test-only')
  await fireEvent.click(submit)
  await waitFor(() => expect(rebindBackupStorage).toHaveBeenCalledWith({ driver: 'local', password: 'test-only' }))
})

it('只能对失败任务中指定的历史记录逐条确认', async () => {
  const record = { kind: 'history' as const, workspace_id: 2, record_id: 3, digest: 'b'.repeat(64) }
  const job = { id: 'f'.repeat(32), action: 'create' as const, status: 'failed' as const,
    snapshot_id: 'a'.repeat(32), operator: '1', started_at: '2026-01-01T01:00:00Z', missing: [record] }
  vi.mocked(fetchBackups).mockResolvedValue({ available: true, timezone: 'UTC', jobs: [job] })
  mount()
  await fireEvent.click(await screen.findByRole('button', { name: '确认放弃历史文件' }))
  await fireEvent.update(await screen.findByLabelText('当前管理员密码'), 'test-only')
  await fireEvent.click(screen.getByRole('button', { name: '确认放弃' }))
  await waitFor(() => expect(abandonBackupRecord).toHaveBeenCalledWith(job.id, record, 'test-only'))
  expect(screen.queryByRole('button', { name: '确认放弃历史文件' })).toBeNull()
})
