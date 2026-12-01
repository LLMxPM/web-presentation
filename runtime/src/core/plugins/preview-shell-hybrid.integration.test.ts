/**
 * 文件用途：用真实 Vite HTTP 服务验证阶段 3 预打包预览壳与远程 Vue SFC/工作空间组件的混合加载、单实例共享及安全门禁。
 */
// @vitest-environment node

import { mkdtempSync, readFileSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join, resolve } from 'node:path'
import vue from '@vitejs/plugin-vue'
import { afterAll, beforeAll, describe, expect, it, vi } from 'vitest'
import { createServer, type ViteDevServer } from 'vite'

import localKitManifest from '../../runtime-kit/manifest/runtime-kit.manifest.json'
import { buildPrebuiltPreviewShellBundle, PREVIEW_SHELL_BUNDLE_PREFIX, type PreviewShellBundle, loadPrebuiltPreviewShellBundle } from './preview-shell-bundle.mjs'
import runtimeSaaSPreview from './runtime-saas-preview'
import runtimeStandalonePreviewGate from './runtime-standalone-preview-gate'
import runtimeVersionGuard from './runtime-version-guard'
import { formatRuntimeVersionFingerprint, withRuntimeVersionBase } from './runtime-version-identity'

const authMocks = vi.hoisted(() => ({
  jwtVerify: vi.fn(),
}))

vi.mock('jose', () => ({
  createRemoteJWKSet: vi.fn(() => vi.fn()),
  jwtVerify: authMocks.jwtVerify,
}))

vi.mock('../utils/runtime-logger', () => ({
  logRuntimeServer: vi.fn(),
  isRuntimeAccessLogEnabled: () => false,
}))

vi.mock('./runtime-capacity', () => ({
  recordRuntimeWorkload: vi.fn(),
  registerRuntimeCapacityProvider: vi.fn(() => () => {}),
}))

const RUNTIME_ROOT = process.cwd()
const ICON_KIT_PATH = '@runtime-kit/public/components/primitives/Icon.v1.vue'
const THEME_KIT_PATH = '@runtime-kit/public/composables/theme/useTheme.v1'

interface ArtifactFixture {
  claims: Record<string, unknown>
  manifest: Record<string, unknown>
  configBundle: Record<string, unknown>
  modules: Record<string, string>
}

describe('prebundled preview shell hybrid integration', () => {
  let tempRoot = ''
  let server: ViteDevServer | undefined
  let origin = ''
  let versionFingerprint = ''
  let versionBase = ''
  let prebuiltBundle: PreviewShellBundle
  const artifacts = new Map<string, ArtifactFixture>()

  beforeAll(async () => {
    tempRoot = mkdtempSync(join(tmpdir(), 'wp-hybrid-int-'))
    const bundleOutDir = join(tempRoot, '.preview-shell-dist')
    versionFingerprint = formatRuntimeVersionFingerprint()
    versionBase = withRuntimeVersionBase('/runtime', versionFingerprint)

    await buildPrebuiltPreviewShellBundle({
      runtimeRoot: RUNTIME_ROOT,
      outDir: bundleOutDir,
      runtimeVersionFingerprint: versionFingerprint,
    })

    // 复用 tempRoot 构造只含 manifest 的最小伪根以加载已验证文件映射
    const mockLoaderRoot = mkdtempSync(join(tmpdir(), 'wp-hybrid-loader-'))
    tempRoot = `${tempRoot}|${mockLoaderRoot}`
    const { mkdirSync, cpSync, writeFileSync } = await import('node:fs')
    mkdirSync(join(mockLoaderRoot, 'src/runtime-kit/manifest'), { recursive: true })
    writeFileSync(
      join(mockLoaderRoot, 'src/runtime-kit/manifest/runtime-kit.manifest.json'),
      readFileSync(join(RUNTIME_ROOT, 'src/runtime-kit/manifest/runtime-kit.manifest.json'), 'utf8'),
      'utf8',
    )
    cpSync(bundleOutDir, join(mockLoaderRoot, '.preview-shell-dist'), { recursive: true })
    const loaded = loadPrebuiltPreviewShellBundle(mockLoaderRoot, versionFingerprint)
    expect(loaded).not.toBeNull()
    prebuiltBundle = loaded!

    const allKitExports = localKitManifest.exports.filter(
      item => item.import_path === ICON_KIT_PATH || item.import_path === THEME_KIT_PATH,
    )

    artifacts.set('art-project', {
      claims: {
        exp: Math.floor(Date.now() / 1000) + 600,
        jti: 'jti-project',
        tenant_id: 'tenant-1',
        artifact_id: 'art-project',
        preview_kind: 'project',
        scope_type: 'project',
        workspace_id: '1',
        project_id: '2',
        entry_descriptor: { entry_type: 'route', route: '/welcome' },
        asset_base_url: 'https://backend.example.com/assets',
        trace_id: 'trace-project',
        runtime_version_fingerprint: versionFingerprint,
      },
      manifest: {
        artifact_id: 'art-project',
        artifact_kind: 'preview_artifact',
        tenant_id: 'tenant-1',
        preview_kind: 'project',
        owner_scope: { scope_type: 'project', workspace_id: '1', project_id: '2' },
        entry_descriptor: { entry_type: 'route', route: '/welcome' },
        modules: {
          'src/views/Welcome.vue': 'hash-welcome',
          'src/workspace-components/hero_card/v/1.vue': 'hash-card',
          'src/views/BadGsap.vue': 'hash-bad-gsap',
          'src/views/BadInternal.vue': 'hash-bad-internal',
          'src/views/BadUnversioned.vue': 'hash-bad-unversioned',
        },
        assets: {},
      },
      configBundle: {
        app: { app: { name: 'demo', title: 'Demo' }, defaults: { page: { width: 1920, height: 1080 } } },
        routes: { routes: [{ code: 'welcome', path: '/welcome', view: 'views/Welcome.vue', meta: { title: 'Welcome' } }] },
        themes: { defaultTheme: 'light', themes: {} },
        module_resolver: {
          runtime_kit_manifest_version: localKitManifest.version,
          runtime_kit_exports: allKitExports,
        },
      },
      modules: {
        'src/views/Welcome.vue': `
<template>
  <section class="hero-box">{{ count }} - {{ route.path }} <Icon name="star" /> <HeroCard /></section>
</template>
<script setup lang="ts">
import { ref } from 'vue'
import { useRoute } from 'vue-router'
import { useTheme } from '@runtime-kit/public/composables/theme/useTheme.v1'
import Icon from '@runtime-kit/public/components/primitives/Icon.v1.vue'
import HeroCard from '@workspace-components/hero_card/v/1'

const count = ref(1)
const route = useRoute()
const { themeClass } = useTheme()
</script>
<style scoped>
.hero-box { color: #0f172a; }
</style>
`,
        'src/workspace-components/hero_card/v/1.vue': `
<template><div class="badge-pill">{{ label }} - {{ themeClass }}</div></template>
<script setup lang="ts">
import { ref } from 'vue'
import { useTheme } from '@runtime-kit/public/composables/theme/useTheme.v1'
const label = ref('card')
const { themeClass } = useTheme()
</script>
<style scoped>
.badge-pill { border-radius: 999px; }
</style>
`,
        'src/views/BadGsap.vue': `<template><div /></template><script setup lang="ts">import { gsap } from 'gsap'; void gsap;</script>`,
        'src/views/BadInternal.vue': `<template><div /></template><script setup lang="ts">import '@runtime-kit/internal/renderers/model3d/motion/sha256-bytes'</script>`,
        'src/views/BadUnversioned.vue': `<template><div /></template><script setup lang="ts">import '@runtime-kit/public/components/primitives/Icon.vue'</script>`,
      },
    })

    artifacts.set('art-restricted', {
      claims: {
        exp: Math.floor(Date.now() / 1000) + 600,
        jti: 'jti-restricted',
        tenant_id: 'tenant-1',
        artifact_id: 'art-restricted',
        preview_kind: 'project',
        scope_type: 'project',
        workspace_id: '1',
        project_id: '2',
        entry_descriptor: { entry_type: 'route', route: '/welcome' },
        asset_base_url: 'https://backend.example.com/assets',
        trace_id: 'trace-restricted',
        runtime_version_fingerprint: versionFingerprint,
      },
      manifest: {
        artifact_id: 'art-restricted',
        artifact_kind: 'preview_artifact',
        tenant_id: 'tenant-1',
        preview_kind: 'project',
        owner_scope: { scope_type: 'project', workspace_id: '1', project_id: '2' },
        entry_descriptor: { entry_type: 'route', route: '/welcome' },
        modules: { 'src/views/Restricted.vue': 'hash-restricted' },
        assets: {},
      },
      configBundle: {
        module_resolver: {
          runtime_kit_manifest_version: localKitManifest.version,
          runtime_kit_exports: [],
        },
      },
      modules: {
        'src/views/Restricted.vue': `<template><Icon name="star" /></template><script setup lang="ts">import Icon from '@runtime-kit/public/components/primitives/Icon.v1.vue'</script>`,
      },
    })

    artifacts.set('art-page', {
      claims: {
        exp: Math.floor(Date.now() / 1000) + 600,
        jti: 'jti-page',
        tenant_id: 'tenant-1',
        artifact_id: 'art-page',
        preview_kind: 'page',
        scope_type: 'project',
        workspace_id: '1',
        project_id: '2',
        entry_descriptor: { entry_type: 'module', module_path: 'src/views/SinglePage.vue' },
        asset_base_url: 'https://backend.example.com/assets',
        trace_id: 'trace-page',
        runtime_version_fingerprint: versionFingerprint,
      },
      manifest: {
        artifact_id: 'art-page',
        artifact_kind: 'page_visual_edit_preview',
        tenant_id: 'tenant-1',
        preview_kind: 'page',
        owner_scope: { scope_type: 'project', workspace_id: '1', project_id: '2' },
        entry_descriptor: { entry_type: 'module', module_path: 'src/views/SinglePage.vue' },
        modules: { 'src/views/SinglePage.vue': 'hash-single' },
        assets: {},
      },
      configBundle: {
        module_resolver: {
          runtime_kit_manifest_version: localKitManifest.version,
          runtime_kit_exports: allKitExports,
        },
      },
      modules: {
        'src/views/SinglePage.vue': `<template><div>single</div></template><script setup lang="ts">import { ref } from 'vue'; const x = ref(1); void x;</script>`,
      },
    })

    artifacts.set('art-component', {
      claims: {
        exp: Math.floor(Date.now() / 1000) + 600,
        jti: 'jti-comp',
        tenant_id: 'tenant-1',
        artifact_id: 'art-component',
        preview_kind: 'component',
        scope_type: 'workspace_component',
        workspace_id: '1',
        component_source: 'workspace_component',
        component_code: 'hero_card',
        component_version_no: 1,
        entry_descriptor: { entry_type: 'component_host' },
        asset_base_url: 'https://backend.example.com/assets',
        trace_id: 'trace-comp',
        runtime_version_fingerprint: versionFingerprint,
      },
      manifest: {
        artifact_id: 'art-component',
        tenant_id: 'tenant-1',
        preview_kind: 'component',
        owner_scope: {
          scope_type: 'workspace_component',
          workspace_id: '1',
          component_code: 'hero_card',
          component_version_no: 1,
        },
        entry_descriptor: { entry_type: 'component_host' },
        modules: {},
        assets: {},
      },
      configBundle: {},
      modules: {},
    })

    const tokenToArtifact = new Map<string, string>([
      ['project-token', 'art-project'],
      ['restricted-token', 'art-restricted'],
      ['page-token', 'art-page'],
      ['component-token', 'art-component'],
      ['mismatch-token', 'art-page'],
    ])

    authMocks.jwtVerify.mockImplementation(async (token: string) => {
      const targetArtifact = tokenToArtifact.get(token)
      if (!targetArtifact) {
        throw new Error('expired or invalid preview token')
      }
      return { payload: artifacts.get(targetArtifact)!.claims }
    })

    const realFetch = globalThis.fetch.bind(globalThis)
    vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
      const target = String(url)
      if (target.startsWith('http://127.0.0.1:')) {
        return realFetch(url, init)
      }
      if (!target.startsWith('https://backend.example.com')) {
        throw new Error(`Unexpected fetch URL: ${target}`)
      }
      if (target.endsWith('/internal/runtime/preview-service-token')) {
        const parsedBody = JSON.parse(String(init?.body || '{}'))
        return new Response(
          JSON.stringify({ service_token: `svc-${parsedBody.artifact_id || 'ok'}`, expires_in: 300 }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        )
      }
      const artifactMatch = target.match(/\/preview-artifacts\/([^/]+)\/(manifest|config-bundle|modules)/)
      if (!artifactMatch) {
        return new Response('Not Found', { status: 404 })
      }
      const [, artifactId, kind] = artifactMatch
      const fixture = artifacts.get(artifactId)
      if (!fixture) {
        return new Response('Not Found', { status: 404 })
      }
      if (kind === 'manifest') {
        return new Response(JSON.stringify(fixture.manifest), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        })
      }
      if (kind === 'config-bundle') {
        return new Response(JSON.stringify(fixture.configBundle), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        })
      }
      const modPath = new URL(target).searchParams.get('path') || ''
      const source = fixture.modules[modPath]
      if (!source) {
        return new Response('Module Not Found', { status: 404 })
      }
      return new Response(source, { status: 200, headers: { 'Content-Type': 'text/plain; charset=utf-8' } })
    }))

    server = await createServer({
      configFile: false,
      root: RUNTIME_ROOT,
      base: `${versionBase}/`,
      logLevel: 'silent',
      server: { host: '127.0.0.1', port: 0 },
      optimizeDeps: { noDiscovery: true },
      resolve: {
        alias: {
          '@': resolve(RUNTIME_ROOT, 'src'),
          '@runtime-kit': resolve(RUNTIME_ROOT, 'src/runtime-kit'),
        },
      },
      plugins: [
        runtimeVersionGuard(versionFingerprint),
        runtimeStandalonePreviewGate({ enabled: false }),
        vue(),
        runtimeSaaSPreview({
          jwksUrl: 'https://backend.example.com/.well-known/jwks.json',
          previewAudience: 'runtime-preview',
          backendApiBaseUrl: 'https://backend.example.com',
          loadPreviewShellBundle: () => prebuiltBundle,
          loadPreviewShellCss: async () => ({
            hash: 'cafebabe1234',
            fileName: 'preview-shell.cafebabe1234.css',
            hrefPath: '/__preview-shell/preview-shell.cafebabe1234.css',
            css: ':root{--tw-font-size-base:16px}',
            rawBytes: 31,
          }),
        }),
      ],
    })
    await server.listen()
    const address = server.httpServer!.address() as { port: number }
    origin = `http://127.0.0.1:${address.port}`
  }, 60_000)

  afterAll(async () => {
    vi.unstubAllGlobals()
    await server?.close()
    server = undefined
    for (const dir of tempRoot.split('|').filter(Boolean)) {
      rmSync(dir, { recursive: true, force: true })
    }
  })

  it('项目预览应下发无 /@vite/client 的预打包 HTML，且静态资产全部返回 200 + immutable', async () => {
    const htmlRes = await fetch(`${origin}${versionBase}/__preview?token=project-token`)
    expect(htmlRes.status).toBe(200)
    expect(htmlRes.headers.get('cache-control')).toBe('no-store')
    expect(htmlRes.headers.get('x-runtime-version-fingerprint')).toBe(versionFingerprint)

    const html = await htmlRes.text()
    expect(html).not.toContain('/@vite/client')
    expect(html).not.toContain('/src/main.ts')
    expect(html).toContain(`${versionBase}${PREVIEW_SHELL_BUNDLE_PREFIX}${prebuiltBundle.entryFile}`)

    const assetPaths = [
      prebuiltBundle.entryFile,
      ...prebuiltBundle.entryPreloadFiles,
      ...prebuiltBundle.entryCssFiles,
      prebuiltBundle.sharedEntries.vue,
      prebuiltBundle.sharedEntries.vueRouter,
      prebuiltBundle.sharedEntries.sfcRuntime,
    ]
    for (const relPath of assetPaths) {
      const res = await fetch(`${origin}${versionBase}${PREVIEW_SHELL_BUNDLE_PREFIX}${relPath}`)
      expect(res.status, relPath).toBe(200)
      expect(res.headers.get('cache-control'), relPath).toBe('public, max-age=31536000, immutable')
      expect(res.headers.get('x-runtime-version-fingerprint'), relPath).toBe(versionFingerprint)
    }
  })

  it('远程页面与工作空间组件的 vue/router/Kit/样式导入必须全部路由至共享预打包图', async () => {
    const pageRes = await fetch(
      `${origin}${versionBase}/@runtime-preview/art-project/src/views/Welcome.vue?ctx=project-token`,
    )
    expect(pageRes.status).toBe(200)
    const pageJs = await pageRes.text()

    const expectedSharedVueUrl = `${versionBase}${PREVIEW_SHELL_BUNDLE_PREFIX}${prebuiltBundle.sharedEntries.vue}`
    const expectedSharedRouterUrl = `${versionBase}${PREVIEW_SHELL_BUNDLE_PREFIX}${prebuiltBundle.sharedEntries.vueRouter}`
    const expectedThemeKitUrl = `${versionBase}${PREVIEW_SHELL_BUNDLE_PREFIX}${prebuiltBundle.kitEntries[THEME_KIT_PATH]}`
    const expectedIconKitUrl = `${versionBase}${PREVIEW_SHELL_BUNDLE_PREFIX}${prebuiltBundle.kitEntries[ICON_KIT_PATH]}`
    const expectedSfcRuntimeUrl = `${versionBase}${PREVIEW_SHELL_BUNDLE_PREFIX}${prebuiltBundle.sharedEntries.sfcRuntime}`

    expect(pageJs).toContain(expectedSharedVueUrl)
    expect(pageJs).toContain(expectedSharedRouterUrl)
    expect(pageJs).toContain(expectedThemeKitUrl)
    expect(pageJs).toContain(expectedIconKitUrl)
    expect(pageJs).toContain(expectedSfcRuntimeUrl)
    expect(pageJs).toContain(`${versionBase}/@runtime-preview/art-project/src/workspace-components/hero_card/v/1.vue?ctx=project-token`)

    // 不得绕回开发依赖图或拉取 /@vite/client
    expect(pageJs).not.toContain('/node_modules/.vite/deps/')
    expect(pageJs).not.toContain('/src/runtime-kit/')
    expect(pageJs).not.toContain('/@vite/client')
    expect(pageJs).not.toContain('/@id/__x00__plugin-vue:export-helper')

    // 工作空间组件也应同样收敛到同一份共享入口
    const cardRes = await fetch(
      `${origin}${versionBase}/@runtime-preview/art-project/src/workspace-components/hero_card/v/1.vue?ctx=project-token`,
    )
    expect(cardRes.status).toBe(200)
    const cardJs = await cardRes.text()
    expect(cardJs).toContain(expectedSharedVueUrl)
    expect(cardJs).toContain(expectedThemeKitUrl)
    expect(cardJs).toContain(expectedSfcRuntimeUrl)
    expect(cardJs).not.toContain('/@vite/client')

    // 两侧的 scoped <style> 子请求均应返回 200 且指向 shared-sfc-runtime.updateStyle
    for (const [label, code, ruleMarker] of [
      ['page-style', pageJs, '.hero-box'],
      ['card-style', cardJs, '.badge-pill'],
    ] as const) {
      const styleImportMatch = code.match(/import\s+["']([^"']*type=style[^"']+)["']/)
      expect(styleImportMatch, label).not.toBeNull()
      const styleRes = await fetch(`${origin}${styleImportMatch![1]}`)
      expect(styleRes.status, label).toBe(200)
      const styleJs = await styleRes.text()
      expect(styleJs, label).toContain(expectedSfcRuntimeUrl)
      expect(styleJs, label).toContain('updateStyle')
      expect(styleJs, label).toContain(ruleMarker)
      expect(styleJs, label).not.toContain('/@vite/client')
    }
  })

  it('预打包模式下 GSAP、私有/未版本化/空白名单 Kit 导入及跨版本与过期票据必须全部拒绝', async () => {
    const badGsap = await fetch(
      `${origin}${versionBase}/@runtime-preview/art-project/src/views/BadGsap.vue?ctx=project-token`,
    )
    expect(badGsap.status).toBe(400)
    expect(await badGsap.text()).toContain('SCENE_GSAP_IMPORT_FORBIDDEN')

    const badInternal = await fetch(
      `${origin}${versionBase}/@runtime-preview/art-project/src/views/BadInternal.vue?ctx=project-token`,
    )
    expect(badInternal.status).toBe(403)

    const badUnversioned = await fetch(
      `${origin}${versionBase}/@runtime-preview/art-project/src/views/BadUnversioned.vue?ctx=project-token`,
    )
    expect(badUnversioned.status).toBe(403)

    const badSnapshot = await fetch(
      `${origin}${versionBase}/@runtime-preview/art-restricted/src/views/Restricted.vue?ctx=restricted-token`,
    )
    expect(badSnapshot.status).toBe(403)

    // 跨版本路径返回 409 PREVIEW_VERSION_SKEW
    const wrongVersionBase = withRuntimeVersionBase('/runtime', `${localKitManifest.version}+wrong-build`)
    const wrongBundleAsset = await fetch(
      `${origin}${wrongVersionBase}${PREVIEW_SHELL_BUNDLE_PREFIX}${prebuiltBundle.entryFile}`,
    )
    expect(wrongBundleAsset.status).toBe(409)
    expect(await wrongBundleAsset.json()).toMatchObject({ code: 'PREVIEW_VERSION_SKEW' })

    const wrongRemoteMod = await fetch(
      `${origin}${wrongVersionBase}/@runtime-preview/art-project/src/views/Welcome.vue?ctx=project-token`,
    )
    expect(wrongRemoteMod.status).toBe(409)

    // 过期与 artifact 不匹配票据返回 401/403
    const expiredRes = await fetch(
      `${origin}${versionBase}/@runtime-preview/art-project/src/views/Welcome.vue?ctx=expired-token`,
    )
    expect(expiredRes.status).toBe(401)

    const mismatchRes = await fetch(
      `${origin}${versionBase}/@runtime-preview/art-project/src/views/Welcome.vue?ctx=mismatch-token`,
    )
    expect(mismatchRes.status).toBe(403)
  })

  it('同一 Vite 实例中的单页/可视化编辑与组件预览仍沿用常规开发入口且不受预打包影响', async () => {
    const pageHtmlRes = await fetch(`${origin}${versionBase}/__preview?token=page-token`)
    expect(pageHtmlRes.status).toBe(200)
    const pageHtml = await pageHtmlRes.text()
    expect(pageHtml).toContain(`${versionBase}/@vite/client`)
    expect(pageHtml).toContain(`${versionBase}/src/main.ts`)
    expect(pageHtml).not.toContain(PREVIEW_SHELL_BUNDLE_PREFIX)

    const compHtmlRes = await fetch(`${origin}${versionBase}/__preview?token=component-token`)
    expect(compHtmlRes.status).toBe(200)
    const compHtml = await compHtmlRes.text()
    expect(compHtml).toContain(`${versionBase}/@vite/client`)
    expect(compHtml).toContain(`${versionBase}/src/main.ts`)

    const singlePageRes = await fetch(
      `${origin}${versionBase}/@runtime-preview/art-page/src/views/SinglePage.vue?ctx=page-token`,
    )
    expect(singlePageRes.status).toBe(200)
    const singlePageJs = await singlePageRes.text()
    expect(singlePageJs).not.toContain(PREVIEW_SHELL_BUNDLE_PREFIX)
  })
})
