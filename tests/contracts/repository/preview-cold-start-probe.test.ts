/** 文件功能：校验阶段 0 预览冷启动探针的 URL 脱敏、瀑布分类、依赖链深度与多轮统计汇总逻辑。 */

import { describe, expect, it } from 'vitest'

import {
  classifyWaterfallRequest,
  computeLongestDependencyChain,
  parseProbeCliArgs,
  sanitizeProbeHeaders,
  sanitizeProbeUrl,
  summarizeProbeRuns,
} from '../../../scripts/testing/preview-cold-start-probe.mjs'

describe('preview cold start probe helpers', () => {
  it('sanitizeProbeUrl 应彻底移除查询串、hash 与票据参数', () => {
    const raw = 'https://wp-preview.llmxpm.com/__v/abc/__preview?token=secret.jwt.token&ctx=xyz#welcome'
    expect(sanitizeProbeUrl(raw)).toBe('https://wp-preview.llmxpm.com/__v/abc/__preview')
    expect(sanitizeProbeUrl(raw)).not.toContain('secret.jwt.token')
    expect(sanitizeProbeUrl(raw)).not.toContain('ctx=')
    expect(sanitizeProbeUrl('data:image/png;base64,AAAA')).toBe('data:[redacted]')
  })

  it('sanitizeProbeHeaders 应剔除 Cookie 与鉴权请求头并脱敏重定向地址', () => {
    const cleaned = sanitizeProbeHeaders({
      Cookie: 'session=abc',
      'Set-Cookie': 'sid=123',
      Authorization: 'Bearer secret',
      'X-Runtime-Preview-Context': 'jwt',
      Location: 'https://wp-preview.llmxpm.com/__preview?token=secret',
      'Content-Type': 'text/html; charset=utf-8',
    })

    expect(cleaned).toEqual({
      location: 'https://wp-preview.llmxpm.com/__preview',
      'content-type': 'text/html; charset=utf-8',
    })
  })

  it('classifyWaterfallRequest 应准确归类 YAML、全局样式、预打包壳、预览 Tailwind、导出库与入口/非入口页面', () => {
    expect(classifyWaterfallRequest('https://host/__v/1/node_modules/.vite/deps/yaml.js?v=123', 'text/javascript')).toBe('yaml')
    expect(classifyWaterfallRequest('https://host/__v/1/__preview-shell/bundle/assets/lazy-yaml-abc123.js', 'text/javascript')).toBe('yaml')
    expect(classifyWaterfallRequest('https://host/__v/1/src/styles/global.css?import', 'text/javascript')).toBe('global-css')
    expect(classifyWaterfallRequest('https://host/__v/1/__preview-shell/preview-shell.abc123def456.css', 'text/css')).toBe('preview-shell-css')
    expect(classifyWaterfallRequest('https://host/__v/1/__preview-shell/bundle/assets/style-abc123.css', 'text/css')).toBe('preview-shell-css')
    expect(classifyWaterfallRequest('https://host/__v/1/__preview-shell/bundle/assets/shell-entry-abc123.js', 'text/javascript')).toBe('shell-js')
    expect(classifyWaterfallRequest('https://host/__v/1/__preview-shell/bundle/assets/SourceHanSansSC-abc123.woff2', 'font/woff2')).toBe('other')
    expect(classifyWaterfallRequest('https://host/__v/1/__preview-tailwind.css?artifactId=1&token=t', 'text/css')).toBe('preview-tailwind')
    expect(classifyWaterfallRequest('https://host/__v/1/src/runtime-shell/export/ExportDialog.vue', 'text/javascript')).toBe('export')
    expect(classifyWaterfallRequest('https://host/__v/1/__preview-shell/bundle/assets/ExportDialog-abc123.js', 'text/javascript')).toBe('export')
    expect(classifyWaterfallRequest('https://host/__v/1/node_modules/.vite/deps/pptxgenjs.js?v=123', 'text/javascript')).toBe('export')
    expect(
      classifyWaterfallRequest(
        'https://host/__v/1/@runtime-remote/art1/src/views/Welcome.vue?ctx=secret',
        'text/javascript',
        'src/views/Welcome.vue',
      ),
    ).toBe('entry-page')
    expect(
      classifyWaterfallRequest(
        'https://host/__v/1/@runtime-remote/art1/src/views/Slide2.vue?ctx=secret',
        'text/javascript',
        'src/views/Welcome.vue',
      ),
    ).toBe('non-entry-page')
    expect(classifyWaterfallRequest('https://host/__v/1/src/main.ts', 'text/javascript')).toBe('shell-js')
  })

  it('computeLongestDependencyChain 应计算最长依赖链深度并在存在环时安全截断', () => {
    const result = computeLongestDependencyChain([
      { url: 'https://host/__preview?token=1' },
      { url: 'https://host/src/main.ts', initiatorUrl: 'https://host/__preview?token=1' },
      { url: 'https://host/src/App.vue', initiatorUrl: 'https://host/src/main.ts' },
      { url: 'https://host/src/a.ts', initiatorUrl: 'https://host/src/b.ts' },
      { url: 'https://host/src/b.ts', initiatorUrl: 'https://host/src/a.ts' },
    ])

    expect(result.depth).toBe(3)
    expect(result.chain).toEqual([
      'https://host/__preview',
      'https://host/src/main.ts',
      'https://host/src/App.vue',
    ])
  })

  it('summarizeProbeRuns 应统计完成数、超时数、成功中位数并生成逐轮单行表格', () => {
    const summary = summarizeProbeRuns(
      [
        {
          runIndex: 1,
          status: 'ok',
          titleVisibleMs: 3200,
          jsCssRequestCount: 150,
          jsCssEncodedBytes: 3000000,
          slowestRequest: { url: 'https://host/src/styles/global.css?token=secret', durationMs: 800 },
          exportFirstOpenMs: 420,
        },
        {
          runIndex: 2,
          status: 'timeout',
          timeoutMs: 150000,
          jsCssRequestCount: 120,
          jsCssEncodedBytes: 2100000,
          slowestRequest: null,
        },
        {
          runIndex: 3,
          status: 'ok',
          titleVisibleMs: 3800,
          jsCssRequestCount: 148,
          jsCssEncodedBytes: 2900000,
          slowestRequest: { url: 'https://host/src/main.ts', durationMs: 500 },
          exportFirstOpenMs: 460,
        },
      ],
      {
        versionLabel: 'round-1',
        snapshotLabel: 'welcome-v1',
        networkLabel: 'fast-3g',
      },
    )

    expect(summary.stats).toEqual({
      totalRuns: 3,
      completedCount: 2,
      timedOutCount: 1,
      firstPaintMedianMs: 3500,
      jsCssCountMedian: 149,
      jsCssBytesMedian: 2950000,
      exportFirstOpenMedianMs: 440,
    })
    expect(summary.markdown).toContain('| round-1 | welcome-v1 | fast-3g | 3200 ms | 150 req / 3000000 B | https://host/src/styles/global.css (800 ms) | 导出弹窗 420 ms |')
    expect(summary.markdown).toContain('| round-1 | welcome-v1 | fast-3g | 超时 (>= 150000 ms) | 120 req / 2100000 B | - | - |')
    expect(summary.markdown).not.toContain('token=secret')
  })

  it('parseProbeCliArgs 应正确解析参数与默认网络标签', () => {
    const parsed = parseProbeCliArgs([
      '--url', 'https://wp-demo.llmxpm.com/preview/1',
      '--runs', '3',
      '--network-profile', 'fast-3g',
      '--check-export-first-open',
    ])
    expect(parsed.url).toBe('https://wp-demo.llmxpm.com/preview/1')
    expect(parsed.runs).toBe(3)
    expect(parsed.networkProfile).toBe('fast-3g')
    expect(parsed.networkLabel).toBe('fast-3g')
    expect(parsed.checkExportFirstOpen).toBe(true)
  })
})
