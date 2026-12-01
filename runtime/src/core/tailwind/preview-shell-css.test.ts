/**
 * 文件用途：验证预览壳独立样式表编译、AST 安全压缩、内容哈希稳定性与预构建磁盘缓存读写往返。
 */
// @vitest-environment node

import { existsSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join, resolve } from 'node:path'
import { gzipSync } from 'node:zlib'
import postcss from 'postcss'
import { afterEach, describe, expect, it } from 'vitest'

import { runtimeVisualTailwindCatalog } from '../visual-edit/tailwind/catalog'
import {
  buildPreviewShellSafelist,
  buildPreviewShellStylesheetHref,
  compilePreviewShellCss,
  computePreviewShellCssHash,
  createCssMinifyPlugin,
  loadPrebuiltPreviewShellCss,
  writePrebuiltPreviewShellCss,
} from './preview-shell-css.mjs'

const tempDirs: string[] = []

function createTempRuntimeDir(): string {
  const dir = mkdtempSync(join(tmpdir(), 'wp-preview-shell-css-'))
  tempDirs.push(dir)
  return dir
}

afterEach(() => {
  while (tempDirs.length > 0) {
    const dir = tempDirs.pop()!
    rmSync(dir, { recursive: true, force: true })
  }
})

describe('preview shell css', () => {
  it('AST 压缩插件应移除注释和多余空白，同时安全保留 calc 与 rgb 内部空格', async () => {
    const source = `
      /* 注释应当被删除 */
      :root {
        --tw-font-size-base: 16px;
        --primary: rgb(from var(--theme-text-primary) calc(r + (255 - r) * 0.9) g b / 1);
      }
      .demo-title,
      .demo-subtitle {
        font-size: calc(var(--tw-font-size-base) * 1.5);
        border: 1px solid #e5e7eb;
      }
    `
    const result = await postcss([createCssMinifyPlugin()]).process(source, { from: undefined })

    expect(result.css).not.toContain('注释应当被删除')
    expect(result.css).toContain('--tw-font-size-base:16px')
    expect(result.css).toContain('calc(var(--tw-font-size-base) * 1.5)')
    expect(result.css).toContain('calc(r + (255 - r) * 0.9)')
    expect(result.css).toContain('border:1px solid #e5e7eb}')
    expect(result.css).toContain('.demo-title,.demo-subtitle{')
  })

  it('compilePreviewShellCss 应输出带内容哈希的压缩 CSS 并保留 :root 基准字号', async () => {
    const runtimeRoot = resolve(process.cwd())
    const asset = await compilePreviewShellCss({ runtimeRoot, mode: 'full' })

    expect(asset.hash).toMatch(/^[0-9a-f]{12}$/)
    expect(asset.fileName).toBe(`preview-shell.${asset.hash}.css`)
    expect(asset.hrefPath).toBe(`/__preview-shell/preview-shell.${asset.hash}.css`)
    expect(asset.rawBytes).toBeGreaterThan(0)
    expect(asset.css).toContain('--tw-font-size-base:16px')
    expect(computePreviewShellCssHash(asset.css)).toBe(asset.hash)
    expect(buildPreviewShellStylesheetHref('/__runtime_version/v1.abc/', asset.hrefPath)).toBe(
      `/__runtime_version/v1.abc/__preview-shell/preview-shell.${asset.hash}.css`,
    )
  }, 30_000)

  it('narrow 模式应覆盖全部可视化编辑目录、主题语义类并显著缩减体积', async () => {
    const safelistSet = new Set(buildPreviewShellSafelist())
    for (const group of runtimeVisualTailwindCatalog.groups) {
      for (const option of group.options) {
        expect(safelistSet.has(option.className), `缺少可视化编辑类：${option.className}`).toBe(true)
      }
    }

    const runtimeRoot = resolve(process.cwd())
    const asset = await compilePreviewShellCss({ runtimeRoot })
    const gzipBytes = gzipSync(Buffer.from(asset.css, 'utf8'), { level: 6 }).length

    expect(asset.rawBytes).toBeLessThan(700 * 1024)
    expect(gzipBytes).toBeLessThan(80 * 1024)
    expect(asset.css).toContain('--tw-font-size-base:16px')
    expect(asset.css).toContain('.text-primary')
    expect(asset.css).toContain('.bg-accent1-100')
    expect(asset.css).toContain('.bg-slate-100')
    expect(asset.css).toContain('.grid-cols-3')
    expect(asset.css).toContain('.pt-16')
    expect(asset.css).toContain('.text-4xl')
  }, 30_000)

  it('writePrebuiltPreviewShellCss 与 loadPrebuiltPreviewShellCss 应支持磁盘往返与篡改校验', async () => {
    const runtimeRoot = resolve(process.cwd())
    const tempRoot = createTempRuntimeDir()
    const stylesDir = join(tempRoot, 'src', 'styles')
    const dirFs = await import('node:fs')
    dirFs.mkdirSync(stylesDir, { recursive: true })
    writeFileSync(join(tempRoot, 'index.html'), '<div class="text-primary"></div>', 'utf8')
    writeFileSync(join(stylesDir, 'global.css'), readFileSync(join(runtimeRoot, 'src/styles/global.css'), 'utf8'), 'utf8')

    const written = await writePrebuiltPreviewShellCss(tempRoot, { mode: 'full' })
    const loaded = loadPrebuiltPreviewShellCss(tempRoot)

    expect(loaded).not.toBeNull()
    expect(loaded?.hash).toBe(written.hash)
    expect(loaded?.hrefPath).toBe(written.hrefPath)
    expect(loaded?.css).toBe(written.css)
    expect(existsSync(join(tempRoot, '.preview-shell-css', written.fileName))).toBe(true)

    // 篡改 CSS 内容后哈希不匹配，应拒绝返回损坏产物
    writeFileSync(join(tempRoot, '.preview-shell-css', written.fileName), `${written.css}/*tampered*/`, 'utf8')
    expect(loadPrebuiltPreviewShellCss(tempRoot)).toBeNull()
  }, 30_000)
})
