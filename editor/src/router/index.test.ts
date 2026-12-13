/**
 * 文件功能：验证路由守卫在登录页和受保护页面之间的跳转逻辑。
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'

vi.mock('@/layouts/AdminLayout.vue', () => ({ default: { template: '<div />' } }))
vi.mock('@/views/LoginView.vue', () => ({ default: { template: '<div />' } }))
vi.mock('@/views/EntryView.vue', () => ({ default: { template: '<div />' } }))
vi.mock('@/views/ProjectsView.vue', () => ({ default: { template: '<div />' } }))
vi.mock('@/views/PagesView.vue', () => ({ default: { template: '<div />' } }))
vi.mock('@/views/PageDetailView.vue', () => ({ default: { template: '<div />' } }))
vi.mock('@/views/ComponentsView.vue', () => ({ default: { template: '<div />' } }))
vi.mock('@/views/AssetsView.vue', () => ({ default: { template: '<div />' } }))
vi.mock('@/views/ThemesView.vue', () => ({ default: { template: '<div />' } }))
vi.mock('@/views/WorkspaceStylesView.vue', () => ({ default: { template: '<div />' } }))
vi.mock('@/views/WorkspaceSettingsView.vue', () => ({ default: { template: '<div />' } }))
vi.mock('@/views/WorkspacesView.vue', () => ({ default: { template: '<div />' } }))
vi.mock('@/views/AccountAiModelsView.vue', () => ({ default: { template: '<div />' } }))
vi.mock('@/views/AccountAiPromptView.vue', () => ({ default: { template: '<div />' } }))
vi.mock('@/views/AccountAiCodeStandardsView.vue', () => ({ default: { template: '<div />' } }))
vi.mock('@/views/AccountAiToolsView.vue', () => ({ default: { template: '<div />' } }))
vi.mock('@/views/UsersView.vue', () => ({ default: { template: '<div />' } }))
vi.mock('@/views/AdminSettingsView.vue', () => ({ default: { template: '<div />' } }))
vi.mock('@/views/NotFoundView.vue', () => ({ default: { template: '<div />' } }))
vi.mock('@/views/UiLabView.vue', () => ({ default: { template: '<div />' } }))

import { router } from '@/router'
import { useAuthStore } from '@/stores/auth'

describe('router guard', () => {
  it('首次直达管理中心必须先加载管理员身份再分流，并保留来源', async () => {
    const store = useAuthStore()
    store.user = null
    vi.spyOn(store, 'ensureLoaded').mockImplementation(async () => {
      store.user = {
        id: 1, username: 'admin', display_name: '管理员', role: 'platform_admin',
        status: 'active', last_login_at: null, preview_size_presets: [],
      }
    })
    await router.push('/settings?returnTo=/workspaces/1/home')
    expect(router.currentRoute.value.name).toBe('users')
    expect(router.currentRoute.value.query.returnTo).toBe('/workspaces/1/home')
    // 首次导航会触发路由组件懒加载；整套测试并行执行时 5 秒默认超时不够，这里显式放宽。
  }, 20_000)
  beforeEach(async () => {
    setActivePinia(createPinia())
    const store = useAuthStore()
    vi.spyOn(store, 'ensureLoaded').mockResolvedValue()
    store.$reset()
    await router.push('/login')
  })

  it('未登录访问受保护页面时应跳回登录页', async () => {
    const store = useAuthStore()
    vi.spyOn(store, 'ensureLoaded').mockResolvedValue()
    store.user = null

    await router.push('/')

    expect(router.currentRoute.value.name).toBe('login')
  })

  it('已登录访问登录页时应跳到工作空间页', async () => {
    const store = useAuthStore()
    vi.spyOn(store, 'ensureLoaded').mockResolvedValue()
    store.user = {
      id: 1,
      username: 'admin',
      display_name: '平台系统管理员',
      role: 'platform_admin',
      status: 'active',
      last_login_at: null,
      preview_size_presets: [],
    }

    await router.push('/')
    await router.push('/login')

    expect(router.currentRoute.value.fullPath).toBe('/')
  })

  it('旧 AI 设置路径与子路径应进入 404 兜底页', async () => {
    const store = useAuthStore()
    vi.spyOn(store, 'ensureLoaded').mockResolvedValue()
    store.user = {
      id: 1,
      username: 'admin',
      display_name: '平台系统管理员',
      role: 'platform_admin',
      status: 'active',
      last_login_at: null,
      preview_size_presets: [],
    }

    await router.push('/account/ai-settings')
    expect(router.currentRoute.value.name).toBe('notFound')

    await router.push('/settings/account/ai')
    expect(router.currentRoute.value.name).toBe('notFound')

    await router.push('/account/ai-models')
    expect(router.currentRoute.value.name).toBe('notFound')

    await router.push('/account/agents')
    expect(router.currentRoute.value.name).toBe('notFound')
  })

  it('已登录时应允许进入工作空间组件库页', async () => {
    const store = useAuthStore()
    vi.spyOn(store, 'ensureLoaded').mockResolvedValue()
    store.user = {
      id: 1,
      username: 'admin',
      display_name: '平台系统管理员',
      role: 'platform_admin',
      status: 'active',
      last_login_at: null,
      preview_size_presets: [],
    }

    await router.push('/workspaces/1/components')

    expect(router.currentRoute.value.name).toBe('components')
  })

  it('工作空间主页面应带有右侧 Dock 导航元信息', async () => {
    const store = useAuthStore()
    vi.spyOn(store, 'ensureLoaded').mockResolvedValue()
    store.user = {
      id: 1,
      username: 'admin',
      display_name: '平台系统管理员',
      role: 'platform_admin',
      status: 'active',
      last_login_at: null,
      preview_size_presets: [],
    }

    await router.push('/workspaces/1/home')
    expect(router.currentRoute.value.meta.workspaceNav).toBe('projects')

    await router.push('/workspaces/1/components')
    expect(router.currentRoute.value.meta.workspaceNav).toBe('components')

    await router.push('/workspaces/1/assets')
    expect(router.currentRoute.value.meta.workspaceNav).toBe('assets')

    await router.push('/workspaces/1/themes')
    expect(router.currentRoute.value.meta.workspaceNav).toBe('themes')

    await router.push('/workspaces/1/styles')
    expect(router.currentRoute.value.meta.workspaceNav).toBe('styles')

    await router.push('/workspaces/1/settings')
    expect(router.currentRoute.value.name).toBe('workspaceSettings')
    expect(router.currentRoute.value.meta.workspaceNav).toBe('settings')

    await router.push('/workspaces')
    expect(router.currentRoute.value.name).toBe('workspaces')
    expect(router.currentRoute.value.meta.hideSidebars).toBe(true)
    expect(router.currentRoute.value.meta.globalPageTitle).toBe('全部工作空间')

    await router.push('/workspaces/1/projects/2/pages')
    expect(router.currentRoute.value.meta.workspaceNav).toBe('projects')
    expect(router.currentRoute.value.meta.fullHeight).toBe(true)

    await router.push('/workspaces/1/projects/2/pages/3')
    expect(router.currentRoute.value.meta.workspaceNav).toBe('projects')
    expect(router.currentRoute.value.meta.fullHeight).toBe(true)
  })

  it('开发环境应注册独立且不受鉴权影响的 UI Lab 路由', () => {
    const uiLabRoute = router.getRoutes().find(route => route.name === 'uiLab')

    expect(uiLabRoute?.path).toBe('/ui-lab')
    expect(uiLabRoute?.meta.requiresAuth).toBeUndefined()
  })

  it('已登录时应允许进入空间首页，并把旧项目列表路径重定向到空间首页', async () => {
    const store = useAuthStore()
    vi.spyOn(store, 'ensureLoaded').mockResolvedValue()
    store.user = {
      id: 1,
      username: 'admin',
      display_name: '平台系统管理员',
      role: 'platform_admin',
      status: 'active',
      last_login_at: null,
      preview_size_presets: [],
    }

    await router.push('/workspaces/1/home')
    expect(router.currentRoute.value.name).toBe('workspaceHome')

    await router.push('/workspaces/1/projects')
    expect(router.currentRoute.value.fullPath).toBe('/workspaces/1/home')
    expect(router.currentRoute.value.name).toBe('workspaceHome')
  })

  it('已登录访问未知路径时应进入 404 兜底页', async () => {
    const store = useAuthStore()
    vi.spyOn(store, 'ensureLoaded').mockResolvedValue()
    store.user = {
      id: 1,
      username: 'admin',
      display_name: '平台系统管理员',
      role: 'platform_admin',
      status: 'active',
      last_login_at: null,
      preview_size_presets: [],
    }

    await router.push('/workspaces/1/unknown-page')
    expect(router.currentRoute.value.name).toBe('workspaceNotFound')
    expect(router.currentRoute.value.params.workspaceId).toBe('1')

    await router.push('/missing/path')
    expect(router.currentRoute.value.name).toBe('notFound')
  })

  it('普通用户访问用户管理页时应回到工作空间页', async () => {
    const store = useAuthStore()
    vi.spyOn(store, 'ensureLoaded').mockResolvedValue()
    store.user = {
      id: 2,
      username: 'user',
      display_name: '普通用户',
      role: 'workspace_user',
      status: 'active',
      last_login_at: null,
      preview_size_presets: [],
    }

    await router.push('/admin/users')

    expect(router.currentRoute.value.fullPath).toBe('/')
  })

  it('普通用户访问系统设置页时应回到工作空间页', async () => {
    const store = useAuthStore()
    vi.spyOn(store, 'ensureLoaded').mockResolvedValue()
    store.user = {
      id: 2,
      username: 'user',
      display_name: '普通用户',
      role: 'workspace_user',
      status: 'active',
      last_login_at: null,
      preview_size_presets: [],
    }

    await router.push('/admin/settings')

    expect(router.currentRoute.value.fullPath).toBe('/')
  })

  it('管理员用户应允许进入系统设置页', async () => {
    const store = useAuthStore()
    vi.spyOn(store, 'ensureLoaded').mockResolvedValue()
    store.user = {
      id: 1,
      username: 'admin',
      display_name: '平台系统管理员',
      role: 'platform_admin',
      status: 'active',
      last_login_at: null,
      preview_size_presets: [],
    }

    await router.push('/admin/settings')

    expect(router.currentRoute.value.name).toBe('adminSettings')
  })

  it('访问 /settings 时管理员自动定向至用户管理，普通用户定向至个人 AI 设置', async () => {
    const store = useAuthStore()
    vi.spyOn(store, 'ensureLoaded').mockResolvedValue()

    // 管理员
    store.user = {
      id: 1,
      username: 'admin',
      display_name: '管理员',
      role: 'platform_admin',
      status: 'active',
    } as any

    await router.push('/settings')
    expect(router.currentRoute.value.path).toBe('/settings/platform/users')

    // 普通用户
    store.user = {
      id: 2,
      username: 'user',
      display_name: '普通用户',
      role: 'workspace_user',
      status: 'active',
    } as any

    await router.push('/settings')
    expect(router.currentRoute.value.path).toBe('/settings/account/models')
  })

  it('已登录时应允许直接访问个人设置各一级路由', async () => {
    const store = useAuthStore()
    vi.spyOn(store, 'ensureLoaded').mockResolvedValue()
    store.user = {
      id: 2,
      username: 'user',
      display_name: '普通用户',
      role: 'workspace_user',
      status: 'active',
    } as any

    await router.push('/settings/account/models')
    expect(router.currentRoute.value.name).toBe('accountAiModels')
    expect(router.currentRoute.value.meta.fullHeight).toBe(true)

    await router.push('/settings/account/prompt')
    expect(router.currentRoute.value.name).toBe('accountAiPrompt')

    await router.push('/settings/account/code-standards')
    expect(router.currentRoute.value.name).toBe('accountAiCodeStandards')

    await router.push('/settings/account/tools')
    expect(router.currentRoute.value.name).toBe('accountAiTools')
  })

  it('管理员可正常访问平台级全局 AI 管理页', async () => {
    const store = useAuthStore()
    vi.spyOn(store, 'ensureLoaded').mockResolvedValue()
    store.user = {
      id: 1,
      username: 'admin',
      display_name: '管理员',
      role: 'platform_admin',
      status: 'active',
    } as any

    await router.push('/settings/platform/ai')
    expect(router.currentRoute.value.name).toBe('platformAi')
    expect(router.currentRoute.value.path).toBe('/settings/platform/ai')
  })

  it('未登录访问未知路径时仍应先跳回登录页', async () => {
    const store = useAuthStore()
    vi.spyOn(store, 'ensureLoaded').mockResolvedValue()
    store.user = null

    await router.push('/missing/path')

    expect(router.currentRoute.value.name).toBe('login')
  })
})
