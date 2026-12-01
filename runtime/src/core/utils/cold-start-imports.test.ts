/**
 * 文件用途：防止首屏入口重新引入 YAML 解析器或重型导出服务/依赖的静态导入，守卫冷启动第一轮优化成果。
 */
// @vitest-environment node

import { existsSync, readFileSync, statSync } from 'node:fs'
import { dirname, join, relative, resolve } from 'node:path'
import { describe, expect, it } from 'vitest'

const RUNTIME_SRC_ROOT = resolve(process.cwd(), 'src')

const FORBIDDEN_EXTERNAL_PACKAGES = new Set([
  'yaml',
  'pptxgenjs',
  'jspdf',
  '@zumer/snapdom',
  'fflate',
])

const FORBIDDEN_LOCAL_PATH_PATTERNS = [
  'runtime-shell/export/ExportDialog.vue',
  'runtime-shell/export/useExportRunner',
  'core/services/PDFExportService',
  'core/services/BrowserPrintService',
  'core/services/PPTXExportService',
  'core/services/PageCaptureService',
  'core/services/pptx/',
  'core/services/export/',
]

/**
 * 解析模块内的静态 import/export specifier（跳过仅类型导入）。
 * @param filePath 源文件绝对路径
 * @returns 静态导入标识数组
 */
function extractStaticImportSpecifiers(filePath: string): string[] {
  const raw = readFileSync(filePath, 'utf8')
  let scriptCode = raw
  if (filePath.endsWith('.vue')) {
    const blocks: string[] = []
    const scriptBlockRe = /<script[^>]*>([\s\S]*?)<\/script>/g
    let match: RegExpExecArray | null
    while ((match = scriptBlockRe.exec(raw))) {
      blocks.push(match[1])
    }
    scriptCode = blocks.join('\n')
  }

  const specifiers: string[] = []
  const importRe = /(?:^|\n)\s*(?:import|export)\s+(?!type\b)(?:[\s\S]*?\s+from\s+)?['"]([^'"]+)['"]/g
  let match: RegExpExecArray | null
  while ((match = importRe.exec(scriptCode))) {
    specifiers.push(match[1])
  }
  return specifiers
}

/**
 * 将导入路径解析为本地源文件或外部依赖名。
 * @param specifier 导入路径
 * @param fromFile 发起导入的文件绝对路径
 * @returns 解析结果
 */
function resolveImportTarget(specifier: string, fromFile: string): { file?: string; external?: string } {
  if (!specifier.startsWith('.') && !specifier.startsWith('@/') && !specifier.startsWith('@runtime-kit/') && !specifier.startsWith('/src/')) {
    return { external: specifier }
  }

  let basePath: string
  if (specifier.startsWith('@/')) {
    basePath = join(RUNTIME_SRC_ROOT, specifier.slice(2))
  } else if (specifier.startsWith('@runtime-kit/')) {
    basePath = join(RUNTIME_SRC_ROOT, 'runtime-kit', specifier.slice('@runtime-kit/'.length))
  } else if (specifier.startsWith('/src/')) {
    basePath = join(RUNTIME_SRC_ROOT, specifier.slice(5))
  } else {
    basePath = resolve(dirname(fromFile), specifier)
  }

  const candidates = [
    basePath,
    `${basePath}.ts`,
    `${basePath}.js`,
    `${basePath}.mjs`,
    `${basePath}.vue`,
    join(basePath, 'index.ts'),
    join(basePath, 'index.js'),
  ]
  for (const candidate of candidates) {
    if (existsSync(candidate) && statSync(candidate).isFile()) {
      return { file: candidate }
    }
  }
  return {}
}

/**
 * 收集从指定入口集合可达的全部静态本地模块与外部包。
 * @param entryRelativePaths 相对于 src/ 的入口文件路径数组
 * @returns 静态本地模块路径（POSIX）与外部包集合
 */
function collectStaticClosure(entryRelativePaths: string[]): { localFiles: string[]; externals: string[] } {
  const visited = new Set<string>()
  const externals = new Set<string>()

  function walk(filePath: string): void {
    if (visited.has(filePath)) return
    visited.add(filePath)
    for (const specifier of extractStaticImportSpecifiers(filePath)) {
      const target = resolveImportTarget(specifier, filePath)
      if (target.external) {
        externals.add(target.external)
      } else if (target.file) {
        walk(target.file)
      }
    }
  }

  for (const entry of entryRelativePaths) {
    walk(join(RUNTIME_SRC_ROOT, entry))
  }

  return {
    localFiles: [...visited].map(file => relative(RUNTIME_SRC_ROOT, file).replace(/\\/g, '/')).sort(),
    externals: [...externals].sort(),
  }
}

describe('首屏冷启动静态依赖守卫', () => {
  it('项目预览与构建入口静态闭包不应拉入 yaml 或导出依赖链', () => {
    const closure = collectStaticClosure([
      'main.ts',
      'core/router/index.ts',
      'runtime-shell/layouts/RuntimeProjectShell.vue',
      'build-release-main.ts',
    ])

    const leakedExternals = closure.externals.filter(pkg => FORBIDDEN_EXTERNAL_PACKAGES.has(pkg))
    expect(leakedExternals).toEqual([])

    const leakedLocals = closure.localFiles.filter(file =>
      FORBIDDEN_LOCAL_PATH_PATTERNS.some(pattern => file.includes(pattern)),
    )
    expect(leakedLocals).toEqual([])
  })

  it('预览主入口 main.ts 不应静态导入 styles/global.css（build-release-main 保持静态导入）', () => {
    const previewClosure = collectStaticClosure([
      'main.ts',
      'core/router/index.ts',
      'runtime-shell/layouts/RuntimeProjectShell.vue',
    ])
    expect(previewClosure.localFiles).not.toContain('styles/global.css')

    const buildClosure = collectStaticClosure(['build-release-main.ts'])
    expect(buildClosure.localFiles).toContain('styles/global.css')
  })
})
