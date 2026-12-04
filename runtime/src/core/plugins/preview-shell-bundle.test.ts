/**
 * 文件用途：验证生产预打包预览壳的构建产物边界、单一共享依赖图、完整性校验与远程源码重写规则。
 */
// @vitest-environment node

import { cpSync, existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, unlinkSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join, resolve } from 'node:path'
import { gzipSync } from 'node:zlib'
import { afterAll, beforeAll, describe, expect, it } from 'vitest'

import localKitManifest from '../../runtime-kit/manifest/runtime-kit.manifest.json'
import {
  buildPrebuiltPreviewShellBundle,
  isPreviewShellBundleEnabled,
  loadPrebuiltPreviewShellBundle,
  PREVIEW_SHELL_BUNDLE_DIR,
  PREVIEW_SHELL_BUNDLE_MANIFEST_NAME,
  resolvePrebuiltBundleContentType,
  rewritePrebundledRemoteModuleCode,
} from './preview-shell-bundle.mjs'

const RUNTIME_ROOT = process.cwd()

/** 创建一个隔离的临时伪 Runtime 根目录，仅复制 Kit 清单并克隆预打包产物以测试完整性门禁。 */
function createMockRuntimeRoot(builtOutDir: string): string {
  const mockRoot = mkdtempSync(join(tmpdir(), 'wp-shell-bundle-check-'))
  mkdirSync(join(mockRoot, 'src/runtime-kit/manifest'), { recursive: true })
  writeFileSync(
    join(mockRoot, 'src/runtime-kit/manifest/runtime-kit.manifest.json'),
    readFileSync(join(RUNTIME_ROOT, 'src/runtime-kit/manifest/runtime-kit.manifest.json'), 'utf8'),
    'utf8',
  )
  cpSync(builtOutDir, join(mockRoot, PREVIEW_SHELL_BUNDLE_DIR), { recursive: true })
  return mockRoot
}

describe('preview shell prebundle builder & loader', () => {
  let baseWorkDir = ''
  let builtOutDir = ''
  let sharedReadonlyRoot = ''
  let builtFingerprint = ''
  const tempRootsToClean: string[] = []

  beforeAll(async () => {
    baseWorkDir = mkdtempSync(join(tmpdir(), 'wp-shell-bundle-build-'))
    tempRootsToClean.push(baseWorkDir)
    builtOutDir = join(baseWorkDir, PREVIEW_SHELL_BUNDLE_DIR)
    builtFingerprint = `${localKitManifest.version}+sha256-test-bundle`

    await buildPrebuiltPreviewShellBundle({
      runtimeRoot: RUNTIME_ROOT,
      outDir: builtOutDir,
      runtimeBuildId: 'sha256-test-bundle',
      runtimeVersionFingerprint: builtFingerprint,
    })

    sharedReadonlyRoot = createMockRuntimeRoot(builtOutDir)
    tempRootsToClean.push(sharedReadonlyRoot)
  }, 60_000)

  afterAll(() => {
    for (const dir of tempRootsToClean.splice(0)) {
      rmSync(dir, { recursive: true, force: true })
    }
  })

  it('构建产物应通过清单与 SHA-256 完整性加载校验', () => {
    const loaded = loadPrebuiltPreviewShellBundle(sharedReadonlyRoot, builtFingerprint)
    expect(loaded).not.toBeNull()
    expect(loaded!.runtimeVersionFingerprint).toBe(builtFingerprint)
    expect(loaded!.fileMap.size).toBeGreaterThan(20)
    expect(loaded!.fileMap.has(loaded!.entryFile)).toBe(true)
    expect(loaded!.entryCssFiles.length).toBe(1)
  }, 20_000)

  it('首屏静态闭包应严格排除重型懒加载依赖并将 JS 体积收敛到有界范围', () => {
    const loaded = loadPrebuiltPreviewShellBundle(sharedReadonlyRoot, builtFingerprint)!

    const firstPaintJsFiles = [loaded.entryFile, ...loaded.entryPreloadFiles]
    const allBuiltFiles = Object.keys(loaded.files)

    // 确认 yaml、导出弹窗与三种宿主视图（含重型第三方依赖）仍以独立懒加载文件存在，而非静默消失或混入首屏
    expect(allBuiltFiles.some(file => file.includes('lazy-yaml'))).toBe(true)
    expect(allBuiltFiles.some(file => file.includes('ExportDialog'))).toBe(true)
    expect(allBuiltFiles.some(file => file.includes('PDFExportService'))).toBe(true)
    expect(allBuiltFiles.some(file => file.includes('PPTXExportService'))).toBe(true)
    expect(allBuiltFiles.some(file => file.includes('StandalonePreviewView'))).toBe(true)
    expect(allBuiltFiles.some(file => file.includes('ComponentPreviewView'))).toBe(true)
    const assetPreviewChunkFile = allBuiltFiles.find(file => file.includes('AssetPreviewView') && file.endsWith('.js'))
    expect(assetPreviewChunkFile).toBeTruthy()
    const assetPreviewChunkCode = readFileSync(loaded.fileMap.get(assetPreviewChunkFile!)!.absPath, 'utf8')
    expect(assetPreviewChunkCode).not.toContain('echarts')
    expect(assetPreviewChunkCode).not.toContain('mathjax')

    const forbiddenFirstPaintMarkers = [
      'lazy-yaml',
      'ExportDialog',
      'PDFExportService',
      'PPTXExportService',
      'BrowserPrintService',
      'StandalonePreviewView',
      'ComponentPreviewView',
      'AssetPreviewView',
      'pptxgenjs',
      'jspdf',
      '@zumer/snapdom',
      'fflate',
      'examples/local/views',
    ]

    let firstPaintJsGzipBytes = 0
    for (const relFile of firstPaintJsFiles) {
      for (const forbidden of forbiddenFirstPaintMarkers) {
        expect(relFile).not.toContain(forbidden)
      }
      const entry = loaded.fileMap.get(relFile)!
      const content = readFileSync(entry.absPath)
      firstPaintJsGzipBytes += gzipSync(content, { level: 6 }).length
      const text = content.toString('utf8')
      expect(text).not.toContain('pptxgenjs')
      expect(text).not.toContain('PptxGenJS')
      expect(text).not.toContain('jsPDF')
    }

    // 包含 tree-shake 后的 @lucide/vue、Vue、Vue Router、GSAP 与壳层核心，gzip 应显著低于 220 KB
    expect(firstPaintJsGzipBytes).toBeLessThan(220 * 1024)
  }, 20_000)

  it('shared-vue、vue-router 与全部 29 个 Kit 入口必须指向同一份运行期单例图', () => {
    const loaded = loadPrebuiltPreviewShellBundle(sharedReadonlyRoot, builtFingerprint)!

    const preloadSet = new Set(loaded.entryPreloadFiles)
    const vendorVueChunk = loaded.entryPreloadFiles.find(file => file.includes('vendor-vue'))
    const shellCoreChunk = loaded.entryPreloadFiles.find(file => file.includes('shell-core'))
    expect(vendorVueChunk).toBeTruthy()
    expect(shellCoreChunk).toBeTruthy()

    const sharedVueCode = readFileSync(loaded.fileMap.get(loaded.sharedEntries.vue)!.absPath, 'utf8')
    const sharedRouterCode = readFileSync(loaded.fileMap.get(loaded.sharedEntries.vueRouter)!.absPath, 'utf8')
    expect(sharedVueCode).toContain(vendorVueChunk!.replace(/^assets\//, ''))
    expect(sharedRouterCode).toContain(vendorVueChunk!.replace(/^assets\//, ''))

    const themeKitFile = loaded.kitEntries['@runtime-kit/public/composables/theme/useTheme.v1']
    const sceneKitFile = loaded.kitEntries['@runtime-kit/public/composables/motion/usePageScene.v1']
    expect(preloadSet.has(vendorVueChunk!)).toBe(true)
    expect(preloadSet.has(shellCoreChunk!)).toBe(true)
    expect(readFileSync(loaded.fileMap.get(themeKitFile)!.absPath, 'utf8')).toContain(shellCoreChunk!.replace(/^assets\//, ''))
    expect(readFileSync(loaded.fileMap.get(sceneKitFile)!.absPath, 'utf8')).toContain(shellCoreChunk!.replace(/^assets\//, ''))

    for (const item of localKitManifest.exports) {
      expect(loaded.kitEntries[item.import_path]).toBeTruthy()
      expect(loaded.fileMap.has(loaded.kitEntries[item.import_path])).toBe(true)
    }
    expect(Object.keys(loaded.kitEntries).length).toBe(localKitManifest.exports.length)

    // 平台字体二进制资产应已纳入产物并标记为 font/woff2
    const fontAssets = Array.from(loaded.fileMap.values()).filter(entry => entry.relativePath.endsWith('.woff2'))
    expect(fontAssets.length).toBeGreaterThanOrEqual(2)
    for (const fontAsset of fontAssets) {
      expect(fontAsset.contentType).toBe('font/woff2')
    }
  }, 20_000)

  it('版本指纹失配、字节篡改、文件缺失或路径穿越时加载器必须拒绝放行', () => {
    // 1. 版本指纹不匹配
    expect(loadPrebuiltPreviewShellBundle(sharedReadonlyRoot, `${localKitManifest.version}+other`)).toBeNull()

    // 创建单份可变副本依次验证路径穿越、字节篡改与文件缺失
    const mutableRoot = createMockRuntimeRoot(builtOutDir)
    tempRootsToClean.push(mutableRoot)
    const manifestPath = join(mutableRoot, PREVIEW_SHELL_BUNDLE_DIR, PREVIEW_SHELL_BUNDLE_MANIFEST_NAME)
    const originalManifestRaw = readFileSync(manifestPath, 'utf8')

    // 2. 清单路径穿越
    const traversalManifest = JSON.parse(originalManifestRaw)
    traversalManifest.files['../escape.js'] = {
      sha256: '0'.repeat(64),
      bytes: 0,
      contentType: 'text/javascript; charset=utf-8',
    }
    writeFileSync(manifestPath, JSON.stringify(traversalManifest), 'utf8')
    expect(loadPrebuiltPreviewShellBundle(mutableRoot, builtFingerprint)).toBeNull()
    writeFileSync(manifestPath, originalManifestRaw, 'utf8')

    // 3. 任意 JS 文件内容篡改
    const baseline = loadPrebuiltPreviewShellBundle(mutableRoot, builtFingerprint)!
    const targetEntry = baseline.fileMap.get(baseline.entryFile)!
    const originalEntryBytes = readFileSync(targetEntry.absPath, 'utf8')
    writeFileSync(targetEntry.absPath, `${originalEntryBytes}\n/*tampered*/`, 'utf8')
    expect(loadPrebuiltPreviewShellBundle(mutableRoot, builtFingerprint)).toBeNull()
    writeFileSync(targetEntry.absPath, originalEntryBytes, 'utf8')

    // 4. 文件缺失
    unlinkSync(baseline.fileMap.get(baseline.sharedEntries.sfcRuntime)!.absPath)
    expect(loadPrebuiltPreviewShellBundle(mutableRoot, builtFingerprint)).toBeNull()
  }, 30_000)

  it('应准确重写远程模块与 style 子请求中的 Vite client 和 export-helper 导入，并保留普通文本', () => {
    const sfcRuntimePath = '/__preview-shell/bundle/assets/shared-sfc-runtime-abc123.js'
    const basePath = '/runtime/__runtime_version/v1.test'
    const source = [
      `import { createHotContext as __vite__createHotContext } from "${basePath}/@vite/client";`,
      `import { updateStyle as __vite__updateStyle, removeStyle as __vite__removeStyle } from '${basePath}/@vite/client'`,
      `import _export_sfc from "${basePath}/@id/__x00__plugin-vue:export-helper";`,
      `const literalNote = "do not touch /@vite/client or /@id/__x00__plugin-vue:export-helper in text";`,
      `import _fallback from "/@id/__x00__plugin-vue:export-helper";`,
    ].join('\n')

    const rewritten = rewritePrebundledRemoteModuleCode(source, { basePath, sfcRuntimePath })
    const expectedTarget = `${basePath}${sfcRuntimePath}`
    expect(rewritten).toContain(`from "${expectedTarget}"`)
    expect(rewritten).toContain(`from '${expectedTarget}'`)
    expect(rewritten).toContain('do not touch /@vite/client or /@id/__x00__plugin-vue:export-helper in text')
    expect(rewritten).not.toMatch(/from\s*["'][^"']*\/@vite\/client["']/)
    expect(rewritten).not.toMatch(/from\s*["'][^"']*\/@id\/__x00__plugin-vue:export-helper["']/)
  })

  it('环境变量开关与产物 MIME 类型映射应符合预期', () => {
    expect(isPreviewShellBundleEnabled(undefined)).toBe(true)
    expect(isPreviewShellBundleEnabled('')).toBe(true)
    expect(isPreviewShellBundleEnabled('true')).toBe(true)
    expect(isPreviewShellBundleEnabled('false')).toBe(false)
    expect(isPreviewShellBundleEnabled('0')).toBe(false)
    expect(isPreviewShellBundleEnabled('DISABLED')).toBe(false)

    expect(resolvePrebuiltBundleContentType('assets/a.js')).toBe('text/javascript; charset=utf-8')
    expect(resolvePrebuiltBundleContentType('assets/a.css')).toBe('text/css; charset=utf-8')
    expect(resolvePrebuiltBundleContentType('assets/font.woff2')).toBe('font/woff2')
    expect(resolvePrebuiltBundleContentType('assets/unknown.bin')).toBe('application/octet-stream')
    expect(existsSync(resolve(RUNTIME_ROOT, PREVIEW_SHELL_BUNDLE_DIR))).toBe(false)
  })
})
