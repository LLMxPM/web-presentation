/**
 * 文件用途：在构建期按 Runtime 版本预打包生产预览壳与共享 Runtime Kit 入口，并提供服务期清单与完整性校验加载能力。
 */

import { createHash } from 'node:crypto'
import { existsSync, mkdirSync, readdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { extname, join, posix, resolve } from 'node:path'

import vue from '@vitejs/plugin-vue'
import autoprefixer from 'autoprefixer'
import tailwindcss from 'tailwindcss'
import { build as viteBuild } from 'vite'

export const PREVIEW_SHELL_BUNDLE_PREFIX = '/__preview-shell/bundle/'
export const PREVIEW_SHELL_BUNDLE_DIR = '.preview-shell-dist'
export const PREVIEW_SHELL_BUNDLE_MANIFEST_NAME = 'preview-shell-bundle.json'
export const PREVIEW_SHELL_BUNDLE_FORMAT_VERSION = 1

const VIRTUAL_ENTRY_PREFIX = '\0preview-shell-virtual:'
const DISABLED_VALUES = new Set(['false', '0', 'off', 'no', 'disabled'])
const KIT_MANIFEST_REL_PATH = 'src/runtime-kit/manifest/runtime-kit.manifest.json'
const BUILD_ID_FILE_NAME = '.runtime-build-id'

const BUNDLE_CONTENT_TYPES = new Map([
  ['.js', 'text/javascript; charset=utf-8'],
  ['.mjs', 'text/javascript; charset=utf-8'],
  ['.css', 'text/css; charset=utf-8'],
  ['.json', 'application/json; charset=utf-8'],
  ['.woff2', 'font/woff2'],
  ['.woff', 'font/woff'],
  ['.ttf', 'font/ttf'],
  ['.otf', 'font/otf'],
  ['.svg', 'image/svg+xml'],
  ['.png', 'image/png'],
  ['.webp', 'image/webp'],
  ['.wasm', 'application/wasm'],
])

const SHARED_SFC_RUNTIME_SOURCE = `
const sheets = new Map();

export function updateStyle(id, content) {
  if (typeof document === 'undefined') return;
  let style = sheets.get(id);
  if (!style) {
    style = document.createElement('style');
    style.setAttribute('type', 'text/css');
    style.setAttribute('data-vite-dev-id', id);
    document.head.appendChild(style);
    sheets.set(id, style);
  }
  style.textContent = content;
}

export function removeStyle(id) {
  const style = sheets.get(id);
  if (style) {
    style.remove();
    sheets.delete(id);
  }
}

export function createHotContext() {
  return {
    accept() {},
    prune() {},
    dispose() {},
    invalidate() {},
    on() {},
    off() {},
    send() {},
    data: {},
  };
}

export function exportSfc(sfc, props) {
  const target = sfc.__vccOpts || sfc;
  for (const [key, val] of props) {
    target[key] = val;
  }
  return target;
}

export default exportSfc;
`.trimStart()

/**
 * 判断生产预打包预览壳功能开关是否启用；未配置时默认开启。
 * @param {string | boolean | null | undefined} [rawValue] 原始环境变量或布尔值
 * @returns {boolean} 是否允许启用预打包壳
 */
export function isPreviewShellBundleEnabled(rawValue = process.env.RUNTIME_PREVIEW_SHELL_BUNDLE_ENABLED) {
  if (typeof rawValue === 'boolean') {
    return rawValue
  }
  const normalized = String(rawValue ?? '').trim().toLowerCase()
  if (!normalized) {
    return true
  }
  return !DISABLED_VALUES.has(normalized)
}

/**
 * 读取 Runtime 构建身份与 Kit 清单版本，生成与 runtime-version-identity 一致的版本指纹。
 * @param {string} runtimeRoot Runtime 根目录
 * @param {{ runtimeBuildId?: string; runtimeVersionFingerprint?: string }} [overrides] 可选覆盖参数
 * @returns {{ runtimeKitVersion: string; runtimeBuildId: string; runtimeVersionFingerprint: string }} 身份结果
 */
export function resolvePreviewShellRuntimeIdentity(runtimeRoot, overrides = {}) {
  const resolvedRoot = resolve(runtimeRoot)
  const kitManifest = readKitManifest(resolvedRoot)
  const runtimeKitVersion = String(kitManifest.version || '').trim() || 'unknown'

  let runtimeBuildId = String(overrides.runtimeBuildId || process.env.RUNTIME_BUILD_ID || '').trim()
  if (!runtimeBuildId) {
    const buildIdPath = join(resolvedRoot, BUILD_ID_FILE_NAME)
    if (existsSync(buildIdPath)) {
      runtimeBuildId = readFileSync(buildIdPath, 'utf8').trim()
    }
  }
  if (!runtimeBuildId) {
    runtimeBuildId = 'dev'
  }

  const runtimeVersionFingerprint = String(overrides.runtimeVersionFingerprint || '').trim()
    || `${runtimeKitVersion}+${runtimeBuildId}`

  return {
    runtimeKitVersion,
    runtimeBuildId,
    runtimeVersionFingerprint,
  }
}

/**
 * 根据产物文件名解析 HTTP Content-Type；对字体和图片等二进制资产返回精确 MIME。
 * @param {string} fileName 产物相对路径或文件名
 * @returns {string} MIME Content-Type
 */
export function resolvePrebuiltBundleContentType(fileName) {
  const ext = extname(String(fileName || '').trim()).toLowerCase()
  return BUNDLE_CONTENT_TYPES.get(ext) || 'application/octet-stream'
}

/**
 * 计算文本或二进制缓冲区的完整 SHA-256 十六进制摘要。
 * @param {Buffer | string} content 原始内容
 * @returns {string} 64 位小写十六进制 SHA-256
 */
function computeSha256Hex(content) {
  return createHash('sha256').update(content).digest('hex')
}

/**
 * 读取并校验本地 `runtime-kit.manifest.json`。
 * @param {string} resolvedRoot 已解析的 Runtime 根目录
 * @returns {{ version?: string; exports?: Array<{ name?: string; import_path?: string }> }} 清单对象
 */
function readKitManifest(resolvedRoot) {
  const manifestPath = join(resolvedRoot, KIT_MANIFEST_REL_PATH)
  return JSON.parse(readFileSync(manifestPath, 'utf8'))
}

/**
 * 判断相对 POSIX 路径是否安全（不含盘符、绝对前缀、`..`、反斜杠或空字节）。
 * @param {unknown} rawPath 待校验路径
 * @returns {string | null} 安全路径；非法时返回 null
 */
function sanitizeRelativePosixPath(rawPath) {
  if (typeof rawPath !== 'string') {
    return null
  }
  const trimmed = rawPath.trim()
  if (!trimmed || trimmed.includes('\\') || trimmed.includes('\0') || trimmed.startsWith('/') || /^[A-Za-z]:/.test(trimmed)) {
    return null
  }
  const normalized = posix.normalize(trimmed)
  if (!normalized || normalized === '.' || normalized.startsWith('../') || normalized.includes('/../') || normalized.endsWith('/..')) {
    return null
  }
  if (normalized !== trimmed) {
    return null
  }
  return normalized
}

/**
 * 构建期 Rollup 分包分类函数：将预览壳运行所需核心收敛为少量大块，同时严格隔离重型懒加载依赖。
 * @param {string} rawId 模块绝对或虚拟 ID
 * @returns {string | undefined} 目标分包名
 */
function classifyShellCoreChunk(rawId) {
  const id = String(rawId || '').replace(/\\/g, '/')
  if (
    id.includes('/src/core/services/')
    || id.includes('/src/core/utils/preview-module')
    || id.includes('/src/core/utils/view-module-local')
    || id.includes('/src/core/scene/dev-debug')
    || id.includes('/src/runtime-shell/export/')
    || id.includes('/src/views/')
    || id.includes('/src/runtime-kit/public/components/')
    || id.includes('/src/runtime-kit/internal/')
    || id.includes('/node_modules/yaml/')
    || id.includes('/node_modules/pptxgenjs/')
    || id.includes('/node_modules/jspdf/')
    || id.includes('/node_modules/@zumer/')
    || id.includes('/node_modules/fflate/')
    || id.includes('/node_modules/three/')
    || id.includes('/node_modules/echarts/')
    || id.includes('/node_modules/mermaid/')
    || id.includes('/node_modules/@mathjax/')
    || id.includes('/node_modules/svg-pan-zoom/')
  ) {
    return undefined
  }
  if (
    id.includes('/src/core/')
    || id.includes('/src/runtime-shell/')
    || id.includes('/src/App.vue')
    || id.includes('/src/runtime-kit/public/composables/theme/useTheme.v1')
    || id.includes('/node_modules/@lucide/vue/')
    || id.includes('plugin-vue:export-helper')
    || id.includes('vite/preload-helper')
  ) {
    return 'shell-core'
  }
  return undefined
}

/**
 * 解析每个 Runtime Kit 公开导出条目在磁盘上的真实文件路径，并检查不存在时明确报错。
 * @param {string} resolvedRoot Runtime 根目录
 * @param {{ name?: string; import_path?: string }} item Kit 清单导出项
 * @returns {{ entryKey: string; importPath: string; absFile: string }} 入口描述
 */
function resolveKitInputEntry(resolvedRoot, item) {
  const name = String(item?.name || '').trim()
  const importPath = String(item?.import_path || '').trim().replace(/\\/g, '/')
  if (!name || !importPath.startsWith('@runtime-kit/')) {
    throw new Error(`非法的 Runtime Kit 导出配置：${JSON.stringify(item)}`)
  }
  const rel = importPath.replace(/^@runtime-kit\//, 'src/runtime-kit/')
  const direct = join(resolvedRoot, rel)
  const candidates = [direct, `${direct}.ts`, `${direct}.js`, `${direct}.mjs`]
  const absFile = candidates.find(candidate => existsSync(candidate))
  if (!absFile) {
    throw new Error(`找不到 Runtime Kit 入口文件：${importPath}`)
  }
  return {
    entryKey: `kit/${name}`,
    importPath,
    absFile,
  }
}

/**
 * 递归遍历磁盘目录收集产物文件，返回相对 `outDir` 的 POSIX 路径（不含清单文件本身）。
 * @param {string} rootDir 输出根目录
 * @param {string} [prefix] 当前递归前缀
 * @returns {string[]} 排序后的相对路径列表
 */
function collectOutputFiles(rootDir, prefix = '') {
  const currentDir = prefix ? join(rootDir, prefix) : rootDir
  const entries = readdirSync(currentDir, { withFileTypes: true })
  const results = []
  for (const entry of entries) {
    const rel = prefix ? `${prefix}/${entry.name}` : entry.name
    if (entry.isDirectory()) {
      results.push(...collectOutputFiles(rootDir, rel))
    } else if (entry.isFile() && rel !== PREVIEW_SHELL_BUNDLE_MANIFEST_NAME) {
      results.push(rel)
    }
  }
  return results.sort()
}

/**
 * 递归收集指定入口 chunk 的全部静态依赖 chunk（不含入口自身，按拓扑顺序去重）。
 * @param {string} entryFile 入口 chunk 文件名
 * @param {Map<string, { type: string; imports?: string[] }>} chunkByFile 所有输出项索引
 * @returns {string[]} 需要预加载的静态 chunk 路径列表
 */
function collectStaticImportClosure(entryFile, chunkByFile) {
  const ordered = []
  const visited = new Set([entryFile])

  function walk(fileName) {
    const chunk = chunkByFile.get(fileName)
    if (!chunk || chunk.type !== 'chunk' || !Array.isArray(chunk.imports)) {
      return
    }
    for (const depFile of chunk.imports) {
      if (visited.has(depFile)) {
        continue
      }
      visited.add(depFile)
      ordered.push(depFile)
      walk(depFile)
    }
  }

  walk(entryFile)
  return ordered
}

/**
 * 在构建期预打包生产预览壳及其共享 Vue/Router/SFC Runtime 与全部公开 Kit 入口。
 * @param {{ runtimeRoot: string; outDir?: string; runtimeBuildId?: string; runtimeVersionFingerprint?: string }} params 构建参数
 * @returns {Promise<{ manifest: object; outDir: string; summary: object }>} 构建清单与统计摘要
 */
export async function buildPrebuiltPreviewShellBundle({
  runtimeRoot,
  outDir,
  runtimeBuildId,
  runtimeVersionFingerprint,
}) {
  const resolvedRoot = resolve(runtimeRoot)
  const targetOutDir = outDir ? resolve(outDir) : join(resolvedRoot, PREVIEW_SHELL_BUNDLE_DIR)
  const identity = resolvePreviewShellRuntimeIdentity(resolvedRoot, {
    runtimeBuildId,
    runtimeVersionFingerprint,
  })
  const kitManifest = readKitManifest(resolvedRoot)
  const kitEntriesMeta = (kitManifest.exports || []).map(item => resolveKitInputEntry(resolvedRoot, item))

  const virtualModules = new Map([
    [`${VIRTUAL_ENTRY_PREFIX}shared-vue`, `export * from 'vue';\n`],
    [`${VIRTUAL_ENTRY_PREFIX}shared-vue-router`, `export * from 'vue-router';\n`],
    [`${VIRTUAL_ENTRY_PREFIX}shared-sfc-runtime`, SHARED_SFC_RUNTIME_SOURCE],
    [`${VIRTUAL_ENTRY_PREFIX}empty-global-css`, `export {};\n`],
  ])

  const input = {
    'shell-entry': join(resolvedRoot, 'src/main.ts'),
    'shared-vue': `${VIRTUAL_ENTRY_PREFIX}shared-vue`,
    'shared-vue-router': `${VIRTUAL_ENTRY_PREFIX}shared-vue-router`,
    'shared-sfc-runtime': `${VIRTUAL_ENTRY_PREFIX}shared-sfc-runtime`,
  }
  for (const item of kitEntriesMeta) {
    input[item.entryKey] = item.absFile
  }

  // 清理旧目录后重建，避免残留失效内容哈希文件
  rmSync(targetOutDir, { recursive: true, force: true })
  mkdirSync(targetOutDir, { recursive: true })

  const buildResult = await viteBuild({
    configFile: false,
    root: resolvedRoot,
    base: './',
    logLevel: 'warn',
    define: {
      __RUNTIME_BACKEND_BUILD__: 'true',
    },
    css: {
      modules: { localsConvention: 'camelCase' },
      postcss: {
        plugins: [
          tailwindcss(join(resolvedRoot, 'tailwind.config.js')),
          autoprefixer(),
        ],
      },
    },
    resolve: {
      alias: {
        '@': resolve(resolvedRoot, 'src'),
        '@runtime-kit': resolve(resolvedRoot, 'src/runtime-kit'),
        '@components': resolve(resolvedRoot, 'src/components'),
        '@views': resolve(resolvedRoot, 'src/views'),
        '@utils': resolve(resolvedRoot, 'src/utils'),
        '@types': resolve(resolvedRoot, 'src/types'),
        '@styles': resolve(resolvedRoot, 'src/styles'),
      },
    },
    plugins: [
      {
        name: 'preview-shell-virtual-entries',
        enforce: 'pre',
        resolveId(id) {
          if (virtualModules.has(id)) {
            return id
          }
          const normalized = String(id || '').replace(/\\/g, '/')
          if (normalized.endsWith('/styles/global.css') || normalized === './styles/global.css') {
            return `${VIRTUAL_ENTRY_PREFIX}empty-global-css`
          }
          return null
        },
        load(id) {
          if (virtualModules.has(id)) {
            return virtualModules.get(id)
          }
          return null
        },
      },
      vue(),
    ],
    build: {
      outDir: targetOutDir,
      emptyOutDir: true,
      cssCodeSplit: false,
      manifest: false,
      sourcemap: false,
      modulePreload: false,
      rollupOptions: {
        input,
        preserveEntrySignatures: 'strict',
        output: {
          codeSplitting: {
            groups: [
              {
                name: 'vendor-vue',
                priority: 30,
                test: /[\\/]node_modules[\\/](?:vue|@vue|vue-router)[\\/]/,
              },
              {
                name: 'vendor-gsap',
                priority: 25,
                test: /[\\/]node_modules[\\/]gsap[\\/]/,
              },
              {
                name: 'lazy-yaml',
                priority: 20,
                test: /[\\/]node_modules[\\/]yaml[\\/]/,
              },
              {
                name: 'shell-core',
                priority: 10,
                test(id) {
                  return Boolean(classifyShellCoreChunk(id))
                },
              },
            ],
          },
        },
      },
    },
  })

  const output = Array.isArray(buildResult) ? buildResult[0].output : buildResult.output
  const chunkByName = new Map()
  const chunkByFile = new Map()
  const entryCssFiles = []

  for (const item of output) {
    chunkByFile.set(item.fileName, item)
    if (item.type === 'chunk' && item.isEntry && item.name) {
      chunkByName.set(item.name, item)
    } else if (item.type === 'asset' && item.fileName.endsWith('.css')) {
      entryCssFiles.push(item.fileName)
    }
  }
  entryCssFiles.sort()

  const shellEntry = chunkByName.get('shell-entry')
  const sharedVueChunk = chunkByName.get('shared-vue')
  const sharedRouterChunk = chunkByName.get('shared-vue-router')
  const sharedSfcRuntimeChunk = chunkByName.get('shared-sfc-runtime')
  if (!shellEntry || !sharedVueChunk || !sharedRouterChunk || !sharedSfcRuntimeChunk) {
    throw new Error('预打包预览壳缺少必要入口 chunk。')
  }

  const entryPreloadFiles = collectStaticImportClosure(shellEntry.fileName, chunkByFile)
  const kitEntries = {}
  for (const item of kitEntriesMeta) {
    const chunk = chunkByName.get(item.entryKey)
    if (!chunk) {
      throw new Error(`预打包预览壳缺少 Kit 入口产物：${item.importPath}`)
    }
    kitEntries[item.importPath] = chunk.fileName
  }

  const diskFiles = collectOutputFiles(targetOutDir)
  const files = {}
  for (const relPath of diskFiles) {
    const content = readFileSync(join(targetOutDir, relPath))
    files[relPath] = {
      sha256: computeSha256Hex(content),
      bytes: content.length,
      contentType: resolvePrebuiltBundleContentType(relPath),
    }
  }

  const manifest = {
    formatVersion: PREVIEW_SHELL_BUNDLE_FORMAT_VERSION,
    runtimeKitVersion: identity.runtimeKitVersion,
    runtimeBuildId: identity.runtimeBuildId,
    runtimeVersionFingerprint: identity.runtimeVersionFingerprint,
    entryFile: shellEntry.fileName,
    entryPreloadFiles,
    entryCssFiles,
    sharedEntries: {
      vue: sharedVueChunk.fileName,
      vueRouter: sharedRouterChunk.fileName,
      sfcRuntime: sharedSfcRuntimeChunk.fileName,
    },
    kitEntries,
    files,
  }

  writeFileSync(
    join(targetOutDir, PREVIEW_SHELL_BUNDLE_MANIFEST_NAME),
    `${JSON.stringify(manifest, null, 2)}\n`,
    'utf8',
  )

  const entryRawBytes = [shellEntry.fileName, ...entryPreloadFiles, ...entryCssFiles]
    .reduce((sum, rel) => sum + (files[rel]?.bytes || 0), 0)

  return {
    manifest,
    outDir: targetOutDir,
    summary: {
      entryFile: shellEntry.fileName,
      preloadCount: entryPreloadFiles.length,
      cssCount: entryCssFiles.length,
      kitCount: Object.keys(kitEntries).length,
      totalFileCount: diskFiles.length,
      entryRawBytes,
      runtimeVersionFingerprint: identity.runtimeVersionFingerprint,
    },
  }
}

/**
 * 校验并加载磁盘上已预打包的生产预览壳清单；任一版本不匹配、路径非法或哈希篡改时返回 null。
 * @param {string} runtimeRoot Runtime 根目录
 * @param {string} expectedFingerprint 当前运行进程的期望版本指纹
 * @returns {object | null} 验证通过后的预打包壳描述与文件索引
 */
export function loadPrebuiltPreviewShellBundle(runtimeRoot, expectedFingerprint) {
  const resolvedRoot = resolve(runtimeRoot)
  const bundleDir = join(resolvedRoot, PREVIEW_SHELL_BUNDLE_DIR)
  const manifestPath = join(bundleDir, PREVIEW_SHELL_BUNDLE_MANIFEST_NAME)
  if (!existsSync(manifestPath)) {
    return null
  }

  try {
    const manifest = JSON.parse(readFileSync(manifestPath, 'utf8'))
    if (manifest?.formatVersion !== PREVIEW_SHELL_BUNDLE_FORMAT_VERSION) {
      return null
    }
    if (!expectedFingerprint || String(manifest?.runtimeVersionFingerprint || '') !== expectedFingerprint) {
      return null
    }

    const rawFiles = manifest?.files
    if (!rawFiles || typeof rawFiles !== 'object' || Array.isArray(rawFiles)) {
      return null
    }

    const fileMap = new Map()
    for (const [rawRelPath, meta] of Object.entries(rawFiles)) {
      const safeRel = sanitizeRelativePosixPath(rawRelPath)
      if (!safeRel || !meta || typeof meta !== 'object') {
        return null
      }
      const expectedSha256 = String(meta.sha256 || '').trim().toLowerCase()
      const expectedBytes = Number(meta.bytes)
      if (!/^[0-9a-f]{64}$/.test(expectedSha256) || !Number.isInteger(expectedBytes) || expectedBytes < 0) {
        return null
      }
      const absPath = join(bundleDir, safeRel)
      if (!existsSync(absPath)) {
        return null
      }
      const actualContent = readFileSync(absPath)
      if (actualContent.length !== expectedBytes || computeSha256Hex(actualContent) !== expectedSha256) {
        return null
      }
      fileMap.set(safeRel, {
        relativePath: safeRel,
        absPath,
        sha256: expectedSha256,
        bytes: expectedBytes,
        contentType: String(meta.contentType || resolvePrebuiltBundleContentType(safeRel)),
      })
    }

    const entryFile = sanitizeRelativePosixPath(manifest?.entryFile)
    const sharedVue = sanitizeRelativePosixPath(manifest?.sharedEntries?.vue)
    const sharedRouter = sanitizeRelativePosixPath(manifest?.sharedEntries?.vueRouter)
    const sharedSfcRuntime = sanitizeRelativePosixPath(manifest?.sharedEntries?.sfcRuntime)
    if (!entryFile || !sharedVue || !sharedRouter || !sharedSfcRuntime) {
      return null
    }
    if (!fileMap.has(entryFile) || !fileMap.has(sharedVue) || !fileMap.has(sharedRouter) || !fileMap.has(sharedSfcRuntime)) {
      return null
    }

    if (!Array.isArray(manifest?.entryPreloadFiles) || !Array.isArray(manifest?.entryCssFiles)) {
      return null
    }
    const entryPreloadFiles = []
    for (const rel of manifest.entryPreloadFiles) {
      const safeRel = sanitizeRelativePosixPath(rel)
      if (!safeRel || !fileMap.has(safeRel)) {
        return null
      }
      entryPreloadFiles.push(safeRel)
    }
    const entryCssFiles = []
    for (const rel of manifest.entryCssFiles) {
      const safeRel = sanitizeRelativePosixPath(rel)
      if (!safeRel || !fileMap.has(safeRel)) {
        return null
      }
      entryCssFiles.push(safeRel)
    }

    const rawKitEntries = manifest?.kitEntries
    if (!rawKitEntries || typeof rawKitEntries !== 'object' || Array.isArray(rawKitEntries)) {
      return null
    }
    const kitEntries = {}
    for (const [importPath, rawFile] of Object.entries(rawKitEntries)) {
      const safeRel = sanitizeRelativePosixPath(rawFile)
      if (!safeRel || !fileMap.has(safeRel)) {
        return null
      }
      kitEntries[importPath] = safeRel
    }

    // 要求覆盖当前 Runtime Kit 清单全部公开导出入口，防止半残构建上线
    const localKitManifest = readKitManifest(resolvedRoot)
    for (const item of localKitManifest.exports || []) {
      const importPath = String(item?.import_path || '').trim().replace(/\\/g, '/')
      if (!importPath || !kitEntries[importPath]) {
        return null
      }
    }

    return {
      formatVersion: PREVIEW_SHELL_BUNDLE_FORMAT_VERSION,
      runtimeKitVersion: String(manifest.runtimeKitVersion || ''),
      runtimeBuildId: String(manifest.runtimeBuildId || ''),
      runtimeVersionFingerprint: String(manifest.runtimeVersionFingerprint),
      entryFile,
      entryPreloadFiles,
      entryCssFiles,
      sharedEntries: {
        vue: sharedVue,
        vueRouter: sharedRouter,
        sfcRuntime: sharedSfcRuntime,
      },
      kitEntries,
      files: rawFiles,
      fileMap,
    }
  } catch {
    return null
  }
}

/**
 * 转义正则表达式特殊字符，便于构造精确导入路径匹配器。
 * @param {string} value 原始字符串
 * @returns {string} 转义后的正则片段
 */
function escapeRegExp(value) {
  return String(value).replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
}

/**
 * 将 Vite 转换后的远程模块代码中的 `/@vite/client` 与 `/@id/__x00__plugin-vue:export-helper`
 * 静态导入说明符替换为预打包共享 SFC 运行时入口，避免只读项目预览拉取开发 HMR 客户端。
 * @param {string} code Vite 转换后的 JS 模块源码
 * @param {{ basePath?: string; sfcRuntimePath: string }} options 替换参数
 * @returns {string} 重写后的 JS 模块源码
 */
export function rewritePrebundledRemoteModuleCode(code, { basePath = '', sfcRuntimePath }) {
  const normalizedBase = String(basePath || '').trim() === '/'
    ? ''
    : String(basePath || '').trim().replace(/\/+$/, '')
  const normalizedRuntimePath = String(sfcRuntimePath || '').startsWith('/')
    ? String(sfcRuntimePath)
    : `/${String(sfcRuntimePath || '')}`
  const targetUrl = `${normalizedBase}${normalizedRuntimePath}`

  const candidates = new Set([
    `${normalizedBase}/@vite/client`,
    '/@vite/client',
    `${normalizedBase}/@id/__x00__plugin-vue:export-helper`,
    '/@id/__x00__plugin-vue:export-helper',
  ])

  const pattern = new RegExp(
    `(\\bfrom\\s*|\\bimport\\s*)(['"])(${Array.from(candidates).map(escapeRegExp).join('|')})\\2`,
    'g',
  )
  return String(code || '').replace(pattern, (_match, prefix, quote) => `${prefix}${quote}${targetUrl}${quote}`)
}
