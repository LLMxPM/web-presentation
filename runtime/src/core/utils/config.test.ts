// @vitest-environment jsdom

/**
 * 文件用途：验证运行时配置模块在预加载路由下的默认重定向与空路由兜底行为。
 */

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { setRuntimePreloadedConfig } from './path'

function buildPreloadedConfig(routes: Array<{
  route: string
  component?: string
  meta: {
    title: string
    order: number
    hidden?: boolean
    speakerNotes?: string | null
  }
}>) {
  return {
    app: {
      app: {
        icon: 'slider',
        title: '测试项目',
        description: '测试描述',
          page: {
            width: 1920,
            height: 1080,
            baseFontSize: '16px',
            iconDefaultStrokeWidth: 2,
          },
        features: {
          showPdfExportButton: true,
          menuMode: 'text' as const,
        },
      },
    },
    routes: {
      routes,
    },
    icons: {
      static_icons: [],
    },
  }
}

beforeEach(() => {
  vi.stubGlobal('window', window)
})

afterEach(() => {
  setRuntimePreloadedConfig(undefined)
  vi.unstubAllGlobals()
})

describe('runtime config default routes', () => {
  it('旧配置刷新失败后清除可播放缓存，不保留上次成功配置', async () => {
    const config = buildPreloadedConfig([])
    setRuntimePreloadedConfig(config)
    const { loadRouteConfig } = await import('./config')
    await expect(loadRouteConfig(true)).resolves.toHaveProperty('routes')
    setRuntimePreloadedConfig({ ...config, routes: { playback: { autoStart: true }, routes: [] } })
    await expect(loadRouteConfig(true)).rejects.toHaveProperty('code', 'RUNTIME_SLIDESHOW_SCHEMA_UNSUPPORTED')
    await expect(loadRouteConfig()).rejects.toHaveProperty('code', 'RUNTIME_SLIDESHOW_SCHEMA_UNSUPPORTED')
  })
  it('应使用预加载路由中的首个可见页面作为默认重定向', async () => {
    setRuntimePreloadedConfig(buildPreloadedConfig([
      {
        route: 'page-7',
        component: '@/views/PG20260412001.vue',
        meta: {
          title: '封面页',
          order: 10,
          hidden: false,
        },
      },
      {
        route: 'page-8',
        component: '@/views/PG20260412002.vue',
        meta: {
          title: '隐藏页',
          order: 20,
          hidden: true,
        },
      },
    ]))

    const { getDefaultRouteConfigAsync, reloadAllConfigs } = await import('./config')
    await reloadAllConfigs()
    const defaultRoutes = await getDefaultRouteConfigAsync()

    expect(defaultRoutes[0]).toMatchObject({
      path: '',
      redirect: 'page-7',
    })
  })

  it('无可见业务路由时不应兜底跳转到 home', async () => {
    setRuntimePreloadedConfig(buildPreloadedConfig([]))

    const { getDefaultRouteConfigAsync, reloadAllConfigs } = await import('./config')
    await reloadAllConfigs()
    const defaultRoutes = await getDefaultRouteConfigAsync()

    expect(defaultRoutes.find(route => route.path === '')).toBeUndefined()
    expect(defaultRoutes).toHaveLength(1)
    expect(defaultRoutes[0]).toMatchObject({
      path: '/:pathMatch(.*)*',
      name: 'NotFound',
    })
  })

  it('应从 app.page 解析页面字号与默认图标规格', async () => {
    const { resolveAppPageConfig } = await import('./config')

    expect(resolveAppPageConfig(null).baseFontSize).toBe('24px')
    expect(resolveAppPageConfig({
      app: {
        icon: 'slider',
        title: '页面规格项目',
        description: '',
          page: {
            width: 1366,
            height: 768,
            baseFontSize: '18',
            iconDefaultStrokeWidth: 3,
          },
      },
    })).toEqual({
      width: 1366,
      height: 768,
      baseFontSize: '18px',
      iconDefaultStrokeWidth: 3,
    })
  })

  it('应在路由配置转换时保留演讲者备注', async () => {
    setRuntimePreloadedConfig(buildPreloadedConfig([
      {
        route: 'speaker-page',
        component: '@/views/PG20260605001.vue',
        meta: {
          title: '备注页面',
          order: 10,
          speakerNotes: '演讲模式备注',
        },
      },
    ]))

    const { getRouteConfigsAsync, reloadAllConfigs } = await import('./config')
    await reloadAllConfigs()
    const routeConfigs = await getRouteConfigsAsync()

    expect(routeConfigs[0].meta.speakerNotes).toBe('演讲模式备注')
  })
})

describe('yaml parser lazy loading', () => {
  afterEach(() => {
    vi.doUnmock('yaml')
    vi.resetModules()
  })

  it('预加载配置存在时 initializeConfig 与 loadThemeConfigs 不加载 yaml 解析器', async () => {
    vi.resetModules()
    let yamlImported = false
    const parseSpy = vi.fn()
    vi.doMock('yaml', () => {
      yamlImported = true
      return { parse: parseSpy }
    })

    const fetchSpy = vi.fn()
    vi.stubGlobal('fetch', fetchSpy)

    const { setRuntimePreloadedConfig: setPreloaded } = await import('./path')
    setPreloaded({
      ...buildPreloadedConfig([
        {
          route: 'welcome',
          component: '@/views/Welcome.vue',
          meta: { title: '欢迎页', order: 10 },
        },
      ]),
      themes: {
        themes: {
          white: {
            name: '白色',
            description: '默认',
            palette: {
              text: { primary: '#111', secondary: '#222', invert: '#fff' },
              background: { default: '#fff', invert: '#000' },
              border: { default: '#eee', subtle: '#ddd' },
              link: { default: '#00f', hover: '#00c', visited: '#808' },
              accent: ['#00f'],
            },
            typography: {
              headingfont: 'platform-sans',
              bodyfont: 'platform-sans',
              codefont: 'platform-mono',
            },
          },
        },
        default: { theme: 'white' },
      },
    } as never)

    const { initializeConfig } = await import('./config')
    const { loadThemeConfigs } = await import('../composables/useTheme')
    await initializeConfig()
    await loadThemeConfigs()

    expect(yamlImported).toBe(false)
    expect(parseSpy).not.toHaveBeenCalled()
    expect(fetchSpy).not.toHaveBeenCalled()
  })

  it('无预加载配置时 loadYamlFromUrl 按需加载 yaml、支持缓存，HTTP 失败不加载且非法 YAML 照常抛错', async () => {
    vi.resetModules()
    const realYaml = await vi.importActual<typeof import('yaml')>('yaml')
    let importCount = 0
    const parseSpy = vi.fn((text: string) => realYaml.parse(text))
    vi.doMock('yaml', () => {
      importCount += 1
      return { parse: parseSpy }
    })

    const fetchSpy = vi.fn(async (url: string) => {
      if (url.includes('missing.yaml')) {
        return new Response('Not Found', { status: 404, statusText: 'Not Found' })
      }
      if (url.includes('invalid.yaml')) {
        return new Response('app: [unclosed', { status: 200 })
      }
      return new Response('app:\n  title: 外置配置\n', { status: 200 })
    })
    vi.stubGlobal('fetch', fetchSpy)

    const { loadYamlFromUrl, clearConfigCache } = await import('./config')
    clearConfigCache()

    await expect(loadYamlFromUrl('/config/missing.yaml', false)).rejects.toThrow('加载配置失败')
    expect(importCount).toBe(0)
    expect(parseSpy).not.toHaveBeenCalled()

    const first = await loadYamlFromUrl<{ app: { title: string } }>('/config/app.config.yaml', true)
    const second = await loadYamlFromUrl<{ app: { title: string } }>('/config/app.config.yaml', true)
    expect(first).toEqual({ app: { title: '外置配置' } })
    expect(second).toBe(first)
    expect(importCount).toBe(1)
    expect(parseSpy).toHaveBeenCalledTimes(1)
    expect(fetchSpy).toHaveBeenCalledTimes(2)

    await expect(loadYamlFromUrl('/config/invalid.yaml', false)).rejects.toThrow()
    expect(parseSpy).toHaveBeenCalledTimes(2)
  })
})
