/**
 * 文件功能：定义后台管理路由与鉴权守卫，引入分层的上下文路由视图。
 */
import { createRouter, createWebHistory } from 'vue-router'
import type { RouteLocation } from 'vue-router'

import { useAuthStore } from '@/stores/auth'
import { buildWorkspaceHomePath } from '@/utils/workspace-routes'

/**
 * 将旧工作空间项目列表入口重定向到新的空间首页路由。
 * @param to 当前匹配到的旧路由
 */
function redirectToWorkspaceHome(to: RouteLocation): string {
  const rawWorkspaceId = to.params.workspaceId
  const workspaceId = Array.isArray(rawWorkspaceId) ? rawWorkspaceId[0] : rawWorkspaceId
  return buildWorkspaceHomePath(workspaceId ?? '')
}

/** 仅在本地开发时注册，避免 UI Lab 成为生产环境的可发现入口。 */
const developmentRoutes = import.meta.env.DEV
  ? [
      {
        path: '/ui-lab',
        name: 'uiLab',
        component: () => import('@/views/UiLabView.vue'),
      },
    ]
  : []

const routes = [
  ...developmentRoutes,
  {
    path: '/login',
    name: 'login',
    component: () => import('@/views/LoginView.vue'),
    meta: { guestOnly: true },
  },
  {
    path: '/',
    component: () => import('@/layouts/AdminLayout.vue'),
    meta: { requiresAuth: true },
    children: [
      { path: '', component: () => import('@/views/EntryView.vue') },
      {
        path: 'workspaces',
        name: 'workspaces',
        component: () => import('@/views/WorkspacesView.vue'),
        meta: { hideSidebars: true, globalPageTitle: '全部工作空间' },
      },
      {
        path: 'workspaces/:workspaceId/home',
        name: 'workspaceHome',
        component: () => import('@/views/ProjectsView.vue'),
        meta: { workspaceNav: 'projects' },
      },
      {
        path: 'workspaces/:workspaceId/projects',
        redirect: redirectToWorkspaceHome,
      },
      {
        path: 'workspaces/:workspaceId/components',
        name: 'components',
        component: () => import('@/views/ComponentsView.vue'),
        meta: { fullHeight: true, workspaceNav: 'components' },
      },
      {
        path: 'workspaces/:workspaceId/assets',
        name: 'assets',
        component: () => import('@/views/AssetsView.vue'),
        meta: { fullHeight: true, workspaceNav: 'assets' },
      },
      {
        path: 'workspaces/:workspaceId/themes',
        name: 'themes',
        component: () => import('@/views/ThemesView.vue'),
        meta: { fullHeight: true, workspaceNav: 'themes' },
      },
      {
        path: 'workspaces/:workspaceId/styles',
        name: 'workspaceStyles',
        component: () => import('@/views/WorkspaceStylesView.vue'),
        meta: { fullHeight: true, workspaceNav: 'styles' },
      },
      {
        path: 'workspaces/:workspaceId/settings',
        name: 'workspaceSettings',
        component: () => import('@/views/WorkspaceSettingsView.vue'),
        meta: { workspaceNav: 'settings' },
      },

      { 
        path: 'workspaces/:workspaceId/projects/:projectId/pages',
        name: 'pages',
        component: () => import('@/views/PagesView.vue'),
        meta: { fullHeight: true, workspaceNav: 'projects' },
      },
      { 
        path: 'workspaces/:workspaceId/projects/:projectId/pages/:pageId',
        name: 'pageDetail',
        component: () => import('@/views/PageDetailView.vue'),
        meta: { fullHeight: true, workspaceNav: 'projects' },
      },
      {
        path: 'workspaces/:workspaceId/:pathMatch(.*)*',
        name: 'workspaceNotFound',
        component: () => import('@/views/NotFoundView.vue'),
      },
      {
        path: 'account/access-tokens',
        redirect: (to: RouteLocation) => ({ path: '/settings/account/tokens', query: to.query }),
      },
      {
        path: 'admin/users',
        redirect: (to: RouteLocation) => ({ path: '/settings/platform/users', query: to.query }),
      },
      {
        path: 'admin/settings',
        redirect: (to: RouteLocation) => ({ path: '/settings/platform/settings', query: to.query }),
      },
      {
        path: 'settings',
        name: 'settingsRoot',
        component: () => import('@/layouts/SettingsLayout.vue'),
        meta: { hideSidebars: true, fullHeight: true, globalPageTitle: '设置与管理' },
        children: [
          {
            path: 'account/models',
            name: 'accountAiModels',
            component: () => import('@/views/AccountAiModelsView.vue'),
            meta: { hideSidebars: true, fullHeight: true, globalPageTitle: '设置与管理' },
          },
          {
            path: 'account/prompt',
            name: 'accountAiPrompt',
            component: () => import('@/views/AccountAiPromptView.vue'),
            meta: { hideSidebars: true, fullHeight: true, globalPageTitle: '设置与管理' },
          },
          {
            path: 'account/code-standards',
            name: 'accountAiCodeStandards',
            component: () => import('@/views/AccountAiCodeStandardsView.vue'),
            meta: { hideSidebars: true, fullHeight: true, globalPageTitle: '设置与管理' },
          },
          {
            path: 'account/tools',
            name: 'accountAiTools',
            component: () => import('@/views/AccountAiToolsView.vue'),
            meta: { hideSidebars: true, fullHeight: true, globalPageTitle: '设置与管理' },
          },
          {
            path: 'account/cli',
            name: 'accountCliIntegration',
            component: () => import('@/views/AccountCliIntegrationView.vue'),
            meta: { hideSidebars: true, fullHeight: false, globalPageTitle: '设置与管理' },
          },
          {
            path: 'account/tokens',
            name: 'accountAccessTokens',
            component: () => import('@/views/AccountAccessTokensView.vue'),
            meta: { hideSidebars: true, fullHeight: true, globalPageTitle: '设置与管理' },
          },
          {
            path: 'account/security',
            name: 'accountSecurity',
            component: () => import('@/views/AccountSecurityView.vue'),
            meta: { hideSidebars: true, fullHeight: true, globalPageTitle: '设置与管理' },
          },
          {
            path: 'platform/users',
            name: 'users',
            component: () => import('@/views/UsersView.vue'),
            meta: { hideSidebars: true, platformAdmin: true, globalPageTitle: '设置与管理' },
          },
          {
            path: 'platform/ai',
            name: 'platformAi',
            component: () => import('@/views/PlatformAiManagementView.vue'),
            meta: { hideSidebars: true, platformAdmin: true, globalPageTitle: '设置与管理' },
          },
          {
            path: 'platform/settings',
            name: 'adminSettings',
            component: () => import('@/views/AdminSettingsView.vue'),
            meta: { hideSidebars: true, platformAdmin: true, globalPageTitle: '设置与管理' },
          },
          {
            path: 'platform/backups',
            name: 'platformBackups',
            component: () => import('@/views/AdminBackupsView.vue'),
            meta: { hideSidebars: true, platformAdmin: true, globalPageTitle: '设置与管理' },
          },
        ],
      },
      {
        path: ':pathMatch(.*)*',
        name: 'notFound',
        component: () => import('@/views/NotFoundView.vue'),
      },
    ],
  },
]

export const router = createRouter({
  history: createWebHistory(),
  routes,
})

router.beforeEach(async (to) => {
  const authStore = useAuthStore()
  await authStore.ensureLoaded()

  if (to.meta.requiresAuth && !authStore.user) {
    return { name: 'login', query: { redirect: to.fullPath } }
  }

  if (to.meta.platformAdmin && authStore.user?.role !== 'platform_admin') {
    return { path: '/' }
  }

  if (to.meta.guestOnly && authStore.user) {
    return { path: '/' }
  }

  // 登录态完成加载后再决定管理中心入口，保证直接打开和刷新时角色判断一致。
  if (to.name === 'settingsRoot') {
    return {
      name: authStore.user?.role === 'platform_admin' ? 'users' : 'accountAiModels',
      query: to.query,
    }
  }

  return true
})
