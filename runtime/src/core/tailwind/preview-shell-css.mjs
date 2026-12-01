/**
 * 文件用途：编译、压缩并管理带内容哈希的 Runtime 预览壳独立样式表，供构建期预生成与 Vite serve 按需提供。
 */

import { createHash } from 'node:crypto'
import { existsSync, mkdirSync, readdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { basename, join, resolve } from 'node:path'

import typography from '@tailwindcss/typography'
import autoprefixer from 'autoprefixer'
import postcss from 'postcss'
import tailwindcss from 'tailwindcss'

import { runtimeTailwindSafelist } from './runtime-safelist.js'
import { runtimeTailwindTheme } from './runtime-tailwind-theme.js'

export const PREVIEW_SHELL_CSS_PREFIX = '/__preview-shell/'
export const PREVIEW_SHELL_CSS_ARTIFACT_DIR = '.preview-shell-css'
export const PREVIEW_SHELL_CSS_MANIFEST_NAME = 'manifest.json'

const DEFAULT_PALETTE_COLORS = new Set([
  'slate', 'gray', 'zinc', 'neutral', 'stone', 'red', 'orange', 'amber', 'yellow',
  'lime', 'green', 'emerald', 'teal', 'cyan', 'sky', 'blue', 'indigo', 'violet',
  'purple', 'fuchsia', 'pink', 'rose',
])
const VISUAL_EDIT_PALETTE_COLORS = new Set(['slate', 'red', 'amber', 'green', 'blue', 'violet'])
const VISUAL_EDIT_PALETTE_SCALES = new Set(['50', '100', '500', '700', '900'])
const VISUAL_EDIT_COLOR_PREFIXES = new Set(['text', 'bg', 'border'])

/**
 * 为预览壳生成裁剪后的 safelist：保留全部基础布局、主题语义色、accent 色阶及可视化编辑色阶，
 * 剔除 22 色默认调色板与透明度的笛卡尔积（由 preview-tailwind 按页面/组件源码按需编译）。
 * @returns {string[]} 收窄后的预览壳 safelist
 */
export function buildPreviewShellSafelist() {
  return runtimeTailwindSafelist.filter((candidate) => {
    const cls = String(candidate)
    const opacityScaleMatch = cls.match(/^(text|bg|border|from|via|to)-([a-z0-9]+)-(\d+)\/(\d+)$/)
    if (opacityScaleMatch) {
      const colorName = opacityScaleMatch[2]
      if (DEFAULT_PALETTE_COLORS.has(colorName) || /^accent[1-6]$/.test(colorName)) {
        return false
      }
      return true
    }

    const scaleMatch = cls.match(/^(text|bg|border|from|via|to)-([a-z0-9]+)-(\d+)$/)
    if (!scaleMatch) {
      return true
    }

    const [, prefix, colorName, scale] = scaleMatch
    if (/^accent[1-6]$/.test(colorName)) {
      return VISUAL_EDIT_COLOR_PREFIXES.has(prefix)
    }
    if (DEFAULT_PALETTE_COLORS.has(colorName)) {
      return (
        VISUAL_EDIT_COLOR_PREFIXES.has(prefix)
        && VISUAL_EDIT_PALETTE_COLORS.has(colorName)
        && VISUAL_EDIT_PALETTE_SCALES.has(scale)
      )
    }
    return true
  })
}

/**
 * 将路径转为 POSIX 斜杠格式，避免 Tailwind/fast-glob 在 Windows 下无法匹配反斜杠路径。
 * @param {string} targetPath 原始文件系统路径
 * @returns {string} POSIX 格式路径
 */
function toPosixPath(targetPath) {
  return String(targetPath || '').replace(/\\/g, '/')
}

/**
 * 基于 PostCSS AST 的轻量 CSS 压缩插件：移除注释与结构性空白，安全保留 calc/rgb 函数内部运算符空格。
 * @returns {import('postcss').Plugin} PostCSS 插件实例
 */
export function createCssMinifyPlugin() {
  return {
    postcssPlugin: 'runtime-preview-shell-minify',
    OnceExit(root) {
      root.walkComments((comment) => {
        comment.remove()
      })
      root.walkRules((rule) => {
        rule.raws.before = ''
        rule.raws.between = ''
        rule.raws.after = ''
        rule.raws.semicolon = false
        rule.selector = rule.selector.replace(/\s*,\s*/g, ',').replace(/\s+/g, ' ').trim()
      })
      root.walkAtRules((atRule) => {
        atRule.raws.before = ''
        atRule.raws.between = ''
        atRule.raws.after = ''
        atRule.raws.semicolon = false
        if (atRule.params) {
          atRule.params = atRule.params.replace(/\s+/g, ' ').trim()
        }
      })
      root.walkDecls((decl) => {
        decl.raws.before = ''
        decl.raws.between = ':'
        decl.value = decl.value.replace(/\s+/g, ' ').trim()
      })
    },
  }
}
createCssMinifyPlugin.postcss = true

/**
 * 计算预览壳 CSS 内容的 12 位 SHA-256 哈希标识。
 * @param {string} css 压缩后的 CSS 文本
 * @returns {string} 12 位十六进制内容哈希
 */
export function computePreviewShellCssHash(css) {
  return createHash('sha256').update(css, 'utf8').digest('hex').slice(0, 12)
}

/**
 * 构造预览壳样式表在浏览器中的版本化访问链接。
 * @param {string} assetBase 已包含版本路径的 Runtime 资源基址
 * @param {string} hrefPath 以 `/__preview-shell/` 开头的样式路径
 * @returns {string} 完整 stylesheet href
 */
export function buildPreviewShellStylesheetHref(assetBase, hrefPath) {
  const normalizedBase = String(assetBase || '').trim().replace(/\/+$/, '')
  const normalizedHref = String(hrefPath || '').startsWith('/') ? String(hrefPath) : `/${String(hrefPath || '')}`
  return `${normalizedBase}${normalizedHref}`
}

/**
 * 编译并压缩 Runtime 预览壳全局样式。
 * @param {{ runtimeRoot: string, mode?: 'full' | 'narrow' }} params 编译参数
 * @returns {Promise<{ hash: string, fileName: string, hrefPath: string, css: string, rawBytes: number }>} 样式产物描述
 */
export async function compilePreviewShellCss({ runtimeRoot, mode = 'narrow' }) {
  const resolvedRoot = resolve(runtimeRoot)
  const globalCssPath = join(resolvedRoot, 'src', 'styles', 'global.css')
  const rawGlobalCss = readFileSync(globalCssPath, 'utf8')

  const isFull = mode === 'full'
  const contentFiles = isFull
    ? [
        toPosixPath(join(resolvedRoot, 'index.html')),
        toPosixPath(join(resolvedRoot, 'src', '**', '*.{js,ts,vue}')),
      ]
    : [
        toPosixPath(join(resolvedRoot, 'index.html')),
        toPosixPath(join(resolvedRoot, 'src', 'App.vue')),
        toPosixPath(join(resolvedRoot, 'src', 'BuildReleaseApp.vue')),
        toPosixPath(join(resolvedRoot, 'src', 'runtime-shell', '**', '*.{js,ts,vue}')),
        toPosixPath(join(resolvedRoot, 'src', 'runtime-kit', '**', '*.{js,ts,vue}')),
        toPosixPath(join(resolvedRoot, 'src', 'views', '**', '*.{js,ts,vue}')),
      ]

  const tailwindConfig = {
    content: contentFiles,
    safelist: isFull ? runtimeTailwindSafelist : buildPreviewShellSafelist(),
    theme: runtimeTailwindTheme,
    plugins: [typography],
  }

  const result = await postcss([
    tailwindcss(tailwindConfig),
    autoprefixer(),
    createCssMinifyPlugin(),
  ]).process(rawGlobalCss, { from: globalCssPath })

  const css = result.css
  const hash = computePreviewShellCssHash(css)
  const fileName = `preview-shell.${hash}.css`
  const hrefPath = `${PREVIEW_SHELL_CSS_PREFIX}${fileName}`

  return {
    hash,
    fileName,
    hrefPath,
    css,
    rawBytes: Buffer.byteLength(css, 'utf8'),
  }
}

/**
 * 读取镜像构建阶段预生成的预览壳 CSS 产物；缺失或校验失败时返回 null。
 * @param {string} runtimeRoot Runtime 根目录
 * @returns {{ hash: string, fileName: string, hrefPath: string, css: string, rawBytes: number } | null} 预构建产物
 */
export function loadPrebuiltPreviewShellCss(runtimeRoot) {
  const artifactDir = join(resolve(runtimeRoot), PREVIEW_SHELL_CSS_ARTIFACT_DIR)
  const manifestPath = join(artifactDir, PREVIEW_SHELL_CSS_MANIFEST_NAME)
  if (!existsSync(manifestPath)) {
    return null
  }

  try {
    const manifest = JSON.parse(readFileSync(manifestPath, 'utf8'))
    const fileName = String(manifest?.fileName || '').trim()
    const expectedHash = String(manifest?.hash || '').trim()
    const hrefPath = String(manifest?.hrefPath || '').trim()
    if (!fileName || !expectedHash || !hrefPath.startsWith(PREVIEW_SHELL_CSS_PREFIX)) {
      return null
    }
    if (basename(fileName) !== fileName) {
      return null
    }

    const cssPath = join(artifactDir, fileName)
    if (!existsSync(cssPath)) {
      return null
    }

    const css = readFileSync(cssPath, 'utf8')
    if (computePreviewShellCssHash(css) !== expectedHash) {
      return null
    }

    return {
      hash: expectedHash,
      fileName,
      hrefPath,
      css,
      rawBytes: Buffer.byteLength(css, 'utf8'),
    }
  } catch {
    return null
  }
}

/**
 * 编译预览壳 CSS 并写入 `.preview-shell-css/` 产物目录（先清理旧样式文件）。
 * @param {string} runtimeRoot Runtime 根目录
 * @param {{ mode?: 'full' | 'narrow' }} [options] 编译选项
 * @returns {Promise<{ hash: string, fileName: string, hrefPath: string, css: string, rawBytes: number }>} 写入后的产物
 */
export async function writePrebuiltPreviewShellCss(runtimeRoot, options = {}) {
  const resolvedRoot = resolve(runtimeRoot)
  const artifactDir = join(resolvedRoot, PREVIEW_SHELL_CSS_ARTIFACT_DIR)
  mkdirSync(artifactDir, { recursive: true })

  for (const entry of readdirSync(artifactDir)) {
    if (entry.endsWith('.css')) {
      rmSync(join(artifactDir, entry), { force: true })
    }
  }

  const asset = await compilePreviewShellCss({
    runtimeRoot: resolvedRoot,
    mode: options.mode || 'narrow',
  })

  writeFileSync(join(artifactDir, asset.fileName), asset.css, 'utf8')
  writeFileSync(
    join(artifactDir, PREVIEW_SHELL_CSS_MANIFEST_NAME),
    `${JSON.stringify({
      hash: asset.hash,
      fileName: asset.fileName,
      hrefPath: asset.hrefPath,
      rawBytes: asset.rawBytes,
    }, null, 2)}\n`,
    'utf8',
  )

  return asset
}
