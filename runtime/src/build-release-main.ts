/**
 * 文件用途：Backend build release 专用入口，启动项目演示外壳并排除开发/预览宿主能力。
 */

import { createApp, nextTick } from 'vue'

import BuildReleaseApp from './BuildReleaseApp.vue'
import { loadThemeConfigs } from './core/composables/useTheme'
import { initializeRuntimeExecution } from './core/execution/execution-scope'
import { installMediaPlaybackGuard } from './core/execution/media-playback-guard'
import { mediaPlaybackMode } from './core/execution/execution-policy'
import { isStaticExecution } from './core/static-presentation/types'
import { initializeStaticIcons } from './core/utils/static-icons'
import { initializeConfig } from './core/utils/config'
import { initializeRuntimeFaviconSync } from './core/utils/favicon'
import { initializeRuntimeFontRegistry, waitForRequiredPlatformFonts } from './core/utils/font-registry'
import {
  initializeRenderReadyHost,
  markRenderPreviewMounted,
  markRenderReadyFailure,
  resetRenderPreviewReadiness,
} from './core/utils/render-ready'
import { registerEditorVisualAssetProbe } from './core/utils/visual-assets'
import { createProjectRouter } from './core/router/project-router'

import './styles/global.css'

/**
 * 写入运行时就绪标记，便于外部截图或探测流程识别首屏稳定状态。
 * @param ready 当前构建产物是否已完成首屏稳定等待
 */
function setBuildReleaseRuntimeReady(ready: boolean): void {
  if (typeof window === 'undefined') {
    return
  }
  window.__EDITOR_RUNTIME_PREVIEW_READY__ = ready
}

/**
 * 等待构建产物完成首屏渲染与字体装载。
 */
async function waitForBuildReleaseStabilized(): Promise<void> {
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
 * 初始化并挂载 build release 应用。
 */
async function initializeBuildReleaseApp(): Promise<void> {
  setBuildReleaseRuntimeReady(false)
  // 执行策略必须先于组件挂载确定；构建产物内的截图/导出离屏页依赖 capture 策略提供静态回执。
  const executionPolicy = initializeRuntimeExecution(window.location.search)
  const staticExecution = isStaticExecution(executionPolicy.kind)
  if (staticExecution) {
    installMediaPlaybackGuard({ fallbackMode: mediaPlaybackMode(executionPolicy) })
    initializeRenderReadyHost({ executionContext: executionPolicy.kind })
    registerEditorVisualAssetProbe()
  }

  try {
    await initializeConfig()
    initializeRuntimeFontRegistry()
    await loadThemeConfigs()
    initializeStaticIcons()
    initializeRuntimeFaviconSync()

    const router = await createProjectRouter()
    const app = createApp(BuildReleaseApp)
    app.use(router)

    await router.isReady()
    let navigationGeneration = 0
    if (staticExecution) {
      // 导出复用 iframe 的 hash 导航；每次换页（含同路径新票据）都必须撤销旧回执。
      router.beforeEach(() => {
        navigationGeneration += 1
        resetRenderPreviewReadiness()
      })
      router.afterEach(async (to, _from, failure) => {
        if (failure) return
        const generation = navigationGeneration
        try {
          await waitForBuildReleaseStabilized()
          if (generation !== navigationGeneration) return
          await markRenderPreviewMounted({ executionContext: executionPolicy.kind, routePath: to.path })
        } catch (error) {
          if (generation === navigationGeneration) markRenderReadyFailure(String(error))
        }
      })
    }
    const initialGeneration = navigationGeneration
    app.mount('#app')
    await waitForBuildReleaseStabilized()
    if (staticExecution) {
      if (initialGeneration !== navigationGeneration) return
      // 静态上下文必须等待独立静态呈现回执，导出离屏页据此放行。
      await markRenderPreviewMounted({
        executionContext: executionPolicy.kind,
        routePath: router.currentRoute.value.path,
      })
      setBuildReleaseRuntimeReady(window.__EDITOR_RUNTIME_PREVIEW_READY__ !== false)
    } else {
      setBuildReleaseRuntimeReady(true)
    }
  } catch (error) {
    setBuildReleaseRuntimeReady(false)
    if (staticExecution) markRenderReadyFailure(String(error))
    console.error('Runtime 构建产物初始化失败', error)
    document.body.innerHTML = `
      <div style="display:flex;justify-content:center;align-items:center;height:100vh;font-family:'Web Presentation Sans',Segoe UI,PingFang SC,sans-serif;background:#11141b;color:#f1f5f9;">
        <div style="max-width:640px;margin:0 24px;padding:32px;text-align:center;background:#161b26;border:1px solid rgba(248,113,113,0.42);border-radius:14px;box-shadow:0 28px 64px rgba(0,0,0,0.65);">
          <h1 style="margin:0 0 12px;font-size:22px;color:#f87171;">Runtime 构建产物初始化失败</h1>
          <p style="margin:0 0 16px;font-size:14px;line-height:1.6;color:#94a3b8;">请联系平台侧排查构建快照、入口路由或静态资源是否完整。</p>
          <details style="margin-top:20px;text-align:left;border-top:1px solid rgba(255,255,255,0.09);padding-top:14px;">
            <summary style="cursor:pointer;font-size:13px;color:#cbd5e1;">错误详情</summary>
            <pre style="margin-top:12px;padding:12px;border-radius:8px;background:rgba(9,11,16,0.72);color:#f87171;font-size:12px;overflow:auto;white-space:pre-wrap;">${String(error)}</pre>
          </details>
        </div>
      </div>
    `
  }
}

void initializeBuildReleaseApp()
