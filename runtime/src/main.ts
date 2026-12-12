/**
 * 文件用途：应用入口，负责初始化只读预览运行时、配置系统、主题系统、图标系统与路由。
 */

import { createApp, nextTick } from 'vue'

import App from './App.vue'
import { loadThemeConfigs } from './core/composables/useTheme'
import { registerPageVisualEditSelectionBridge } from './core/visual-edit/browser/selection-bridge'
import { installPreviewSceneBridge } from './core/scene/preview-bridge'
import { initializeStaticIcons } from './core/utils/static-icons'
import { initializeConfig } from './core/utils/config'
import { initializeRuntimeFaviconSync } from './core/utils/favicon'
import { initializeRuntimeFontRegistry, waitForRequiredPlatformFonts } from './core/utils/font-registry'
import { getPreviewEntryNavigationPath, getRuntimePreviewContext, shouldNavigateToPreviewEntryPath } from './core/utils/path'
import { initializeRuntimeExecution } from './core/execution/execution-scope'
import { installMediaPlaybackGuard } from './core/execution/media-playback-guard'
import { mediaPlaybackMode } from './core/execution/execution-policy'
import { isStaticExecution } from './core/static-presentation/types'
import { notifyParentPagePreviewError } from './core/utils/page-preview-parent'
import { registerEditorVisualAssetProbe } from './core/utils/visual-assets'
import {
  initializeRenderReadyHost,
  markRenderPreviewMounted,
  RENDER_READY_PROTOCOL_V2,
  markRenderReadyFailure,
  resetRenderPreviewReadiness,
} from './core/utils/render-ready'
import { installRuntimeClientLogger, reportRuntimeClientError } from './core/utils/client-logger'

/**
 * 写入编辑器截图使用的运行时就绪标记。
 * @param ready 当前预览是否已稳定可截图
 */
function setEditorRuntimePreviewReady(ready: boolean): void {
  if (typeof window === 'undefined') {
    return
  }
  window.__EDITOR_RUNTIME_PREVIEW_READY__ = ready
}

/**
 * 等待预览页面完成首屏渲染与字体装载，再通过 render-ready.v1 通知 Renderer。
 * 关键约束：
 * 1. 需要在应用挂载完成后调用；
 * 2. 双帧仅用于首轮布局，不证明异步页面内容已就绪；
 * 3. 主画布模块与时间轴由 markRenderPreviewMounted 核对，无法确认时不得伪报成功。
 */
async function waitForPreviewStabilized(): Promise<void> {
  await nextTick()
  await new Promise<void>((resolve) => {
    requestAnimationFrame(() => {
      requestAnimationFrame(() => resolve())
    })
  })

  await waitForRequiredPlatformFonts()
  if (document.fonts?.ready) {
    await document.fonts.ready
  }
}

/**
 * 初始化并挂载应用。
 */
async function initializeApp(): Promise<void> {
  setEditorRuntimePreviewReady(false)
  // 执行策略必须先于配置、路由和组件挂载确定，避免页面先自动播放再被暂停。
  const executionPolicy = initializeRuntimeExecution(window.location.search, getRuntimePreviewContext())
  installMediaPlaybackGuard({ fallbackMode: mediaPlaybackMode(executionPolicy) })
  const previewEntryPath = getPreviewEntryNavigationPath()
  const captureProtocol = new URLSearchParams(window.location.search).get('runtimeCaptureProtocol') === '2'
    ? RENDER_READY_PROTOCOL_V2
    : undefined
  initializeRenderReadyHost({
    artifactId: new URLSearchParams(window.location.search).get('artifact'),
    inputDigest: new URLSearchParams(window.location.search).get('input_digest'),
    executionContext: executionPolicy.kind,
    entryPath: previewEntryPath,
    protocol: captureProtocol,
  })
  registerEditorVisualAssetProbe()
  const disposePreviewSceneBridge = installPreviewSceneBridge()
  import.meta.hot?.dispose(disposePreviewSceneBridge)

  try {
    if (typeof document === 'undefined' || !document.querySelector('link[data-runtime-shell-css]')) {
      await import('./styles/global.css')
    }
    await initializeConfig()
    initializeRuntimeFontRegistry()
    await loadThemeConfigs()
    initializeStaticIcons()
    initializeRuntimeFaviconSync()

    const { default: routerPromise } = await import('./core/router')
    const router = await routerPromise
    const app = createApp(App)
    installRuntimeClientLogger(app)
    app.use(router)

    if (shouldNavigateToPreviewEntryPath(previewEntryPath)) {
      const targetPath = previewEntryPath.startsWith('/') ? previewEntryPath : `/${previewEntryPath}`
      // 捕获标记在初始查询串中；进入 hash 路由时必须保留，项目壳据此切换到静态画布。
      const query = new URLSearchParams(window.location.search).get('runtimeCapture') === '1'
        ? { runtimeCapture: '1' }
        : undefined
      await router.replace(query ? { path: targetPath, query } : targetPath)
    }

    await router.isReady()
    if (isStaticExecution(executionPolicy.kind)) {
      let navigationGeneration = 0
      router.beforeEach(() => {
        navigationGeneration += 1
        resetRenderPreviewReadiness()
      })
      router.afterEach(async (to, _from, failure) => {
        if (failure) return
        const generation = navigationGeneration
        try {
          await waitForPreviewStabilized()
          if (generation !== navigationGeneration) return
          await markRenderPreviewMounted({ executionContext: executionPolicy.kind, routePath: to.path })
        } catch (error) {
          if (generation === navigationGeneration) markRenderReadyFailure(String(error))
        }
      })
    }
    app.mount('#app')
    if (import.meta.env.DEV && !isStaticExecution(executionPolicy.kind)) {
      const { installPageSceneDebug } = await import('./core/scene/dev-debug')
      const disposeSceneDebug = installPageSceneDebug(router)
      import.meta.hot?.dispose(disposeSceneDebug)
    }
    const disposeVisualEditSelectionBridge = registerPageVisualEditSelectionBridge()
    if (disposeVisualEditSelectionBridge) {
      window.addEventListener('beforeunload', disposeVisualEditSelectionBridge, { once: true })
    }
    await waitForPreviewStabilized()
    await markRenderPreviewMounted({
      artifactId: new URLSearchParams(window.location.search).get('artifact'),
      inputDigest: new URLSearchParams(window.location.search).get('input_digest'),
      executionContext: executionPolicy.kind,
      entryPath: previewEntryPath,
      routePath: router.currentRoute.value.path,
      protocol: captureProtocol,
    })
    // 以协议状态为准：视觉资源失败时 markRenderPreviewMounted 会写 false，不得无条件覆盖。
    setEditorRuntimePreviewReady(window.__EDITOR_RUNTIME_PREVIEW_READY__ !== false)
  } catch (error) {
    setEditorRuntimePreviewReady(false)
    markRenderReadyFailure(String(error))
    reportRuntimeClientError(error, { message: '应用初始化失败', component: 'runtime-main' })
    notifyParentPagePreviewError(error)
    document.body.innerHTML = `
      <div style="display:flex;justify-content:center;align-items:center;height:100vh;font-family:'Web Presentation Sans',Segoe UI,PingFang SC,sans-serif;background:#11141b;color:#f1f5f9;">
        <div style="max-width:640px;margin:0 24px;padding:32px;text-align:center;background:#161b26;border:1px solid rgba(248,113,113,0.42);border-radius:14px;box-shadow:0 28px 64px rgba(0,0,0,0.65);">
          <h1 style="margin:0 0 12px;font-size:22px;color:#f87171;">Runtime 初始化失败</h1>
          <p style="margin:0 0 16px;font-size:14px;line-height:1.6;color:#94a3b8;">请刷新页面重试；若问题持续，请联系平台侧排查预览上下文、发布产物或内部接口。</p>
          <details style="margin-top:20px;text-align:left;border-top:1px solid rgba(255,255,255,0.09);padding-top:14px;">
            <summary style="cursor:pointer;font-size:13px;color:#cbd5e1;">错误详情</summary>
            <pre style="margin-top:12px;padding:12px;border-radius:8px;background:rgba(9,11,16,0.72);color:#f87171;font-size:12px;overflow:auto;white-space:pre-wrap;">${String(error)}</pre>
          </details>
        </div>
      </div>
    `
  }
}

initializeApp()
