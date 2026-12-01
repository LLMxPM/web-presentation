/** 文件功能：阶段 0 预览冷启动可复测瀑布探针脚本，记录首屏可见耗时、JS/CSS 瀑布、依赖链深度与导出首次打开耗时。 */

import { mkdirSync, writeFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { chromium } from '@playwright/test'

const NETWORK_PROFILES = {
  none: null,
  'fast-3g': { downloadKbps: 1600, uploadKbps: 750, latencyMs: 150 },
  'slow-4g': { downloadKbps: 4000, uploadKbps: 1500, latencyMs: 80 },
}

const EXPORT_PATH_MARKERS = [
  'exportdialog',
  'exportprogress',
  'pptxexportreport',
  'useexportrunner',
  'pdfexportservice',
  'pptxexportservice',
  'browserprintservice',
  'pagecaptureservice',
  'core/services/pptx',
  'core/services/export',
  'pptxgenjs',
  'jspdf',
  'snapdom',
  'fflate',
]

const SENSITIVE_HEADER_KEYS = new Set([
  'cookie',
  'set-cookie',
  'authorization',
  'x-runtime-preview-context',
  'x-runtime-service-token',
])

/**
 * 脱敏 URL：去除完整查询串、hash 与任何票据参数，仅保留 origin + pathname。
 * @param {string} rawUrl 原始 URL
 * @returns {string} 脱敏后的 URL
 */
export function sanitizeProbeUrl(rawUrl) {
  const input = String(rawUrl || '').trim()
  if (!input) {
    return ''
  }
  if (/^(?:data|blob):/i.test(input)) {
    const scheme = input.slice(0, input.indexOf(':') + 1).toLowerCase()
    return `${scheme}[redacted]`
  }
  try {
    const parsed = new URL(input)
    return `${parsed.origin}${parsed.pathname}`
  } catch {
    return input.split('#')[0].split('?')[0]
  }
}

/**
 * 清洗响应头：移除 Cookie、鉴权头，并对重定向等携带 URL 的头值脱敏。
 * @param {Record<string, string>} headers 原始响应头对象
 * @returns {Record<string, string>} 脱敏后的响应头对象
 */
export function sanitizeProbeHeaders(headers = {}) {
  const sanitized = {}
  for (const [key, value] of Object.entries(headers)) {
    const lowerKey = key.toLowerCase()
    if (SENSITIVE_HEADER_KEYS.has(lowerKey)) {
      continue
    }
    const text = String(value ?? '')
    sanitized[lowerKey] = lowerKey === 'location' ? sanitizeProbeUrl(text) : text
  }
  return sanitized
}

/**
 * 依据原始 URL、MIME 与入口模块线索归类首屏瀑布请求。
 * @param {string} rawUrl 原始请求 URL
 * @param {string} [mimeType] 响应 MIME 类型
 * @param {string} [entryModuleHint] 当前预览入口页面模块路径提示
 * @returns {'yaml'|'global-css'|'preview-shell-css'|'preview-tailwind'|'export'|'entry-page'|'non-entry-page'|'shell-js'|'other-css'|'other'} 请求类别
 */
export function classifyWaterfallRequest(rawUrl, mimeType = '', entryModuleHint = '') {
  const rawLower = String(rawUrl || '').toLowerCase()
  const pathOnly = sanitizeProbeUrl(rawUrl).toLowerCase()
  const mimeLower = String(mimeType || '').toLowerCase()
  const normalizedHint = String(entryModuleHint || '')
    .trim()
    .replace(/^@\//, 'src/')
    .replace(/^\/+/, '')
    .toLowerCase()

  if (
    /(?:^|\/)(?:deps\/)?yaml(?:\.js)?(?:$|\?)/.test(pathOnly)
    || /\/deps\/yaml\b/.test(rawLower)
    || /\/lazy-yaml-[a-z0-9_-]+\.m?js\b/.test(pathOnly)
  ) {
    return 'yaml'
  }
  if (pathOnly.includes('src/styles/global.css')) {
    return 'global-css'
  }
  if (EXPORT_PATH_MARKERS.some(marker => pathOnly.includes(marker) || rawLower.includes(marker))) {
    return 'export'
  }
  if (pathOnly.includes('/__preview-shell/')) {
    if (mimeLower.includes('css') || pathOnly.endsWith('.css')) {
      return 'preview-shell-css'
    }
    if (
      mimeLower.includes('javascript')
      || mimeLower.includes('ecmascript')
      || /\.(?:[cm]?js)(?:$|\?)/.test(rawLower)
    ) {
      return 'shell-js'
    }
    return 'other'
  }
  if (pathOnly.includes('__preview-tailwind.css')) {
    return 'preview-tailwind'
  }
  if (normalizedHint && (pathOnly.includes(normalizedHint) || rawLower.includes(normalizedHint))) {
    return 'entry-page'
  }
  if (pathOnly.includes('/src/views/') || rawLower.includes('/src/views/')) {
    return 'non-entry-page'
  }

  const isCss = mimeLower.includes('css') || (pathOnly.endsWith('.css') && !rawLower.includes('?import'))
  if (isCss) {
    return 'other-css'
  }
  const isJs = mimeLower.includes('javascript')
    || mimeLower.includes('ecmascript')
    || /\.(?:[cm]?js|ts|vue)(?:$|\?)/.test(rawLower)
    || rawLower.includes('/@vite/')
    || rawLower.includes('/@id/')
  if (isJs) {
    return 'shell-js'
  }
  return 'other'
}

/**
 * 判断该请求是否属于 JS 或 CSS 资源。
 * @param {string} category classifyWaterfallRequest 返回值
 * @param {string} [mimeType] 响应 MIME 类型
 * @returns {boolean} 是否计入 JS/CSS 汇总口径
 */
function isJsOrCssCategory(category, mimeType = '') {
  if (category !== 'other') {
    return true
  }
  const lower = String(mimeType || '').toLowerCase()
  return lower.includes('javascript') || lower.includes('ecmascript') || lower.includes('css')
}

/**
 * 从 CDP initiator 对象提取父模块 URL。
 * @param {Record<string, any> | undefined} initiator CDP initiator 对象
 * @returns {string} 脱敏后的父 URL，无法提取时返回空串
 */
function extractInitiatorUrl(initiator) {
  if (!initiator || typeof initiator !== 'object') {
    return ''
  }
  if (initiator.url) {
    return sanitizeProbeUrl(initiator.url)
  }
  const frames = initiator.stack?.callFrames
  if (Array.isArray(frames) && frames.length > 0 && frames[0]?.url) {
    return sanitizeProbeUrl(frames[0].url)
  }
  return ''
}

/**
 * 基于 CDP initiator 链路计算首屏瀑布的最长依赖链深度与链路（带环保护）。
 * @param {Array<{url: string, initiatorUrl?: string, initiator?: Record<string, any>}>} requests 请求记录列表
 * @returns {{ depth: number, chain: string[] }} 最长依赖链深度与脱敏链路
 */
export function computeLongestDependencyChain(requests = []) {
  const parentByUrl = new Map()
  for (const req of requests) {
    const url = sanitizeProbeUrl(req.url)
    if (!url || parentByUrl.has(url)) {
      continue
    }
    const parentUrl = req.initiatorUrl ? sanitizeProbeUrl(req.initiatorUrl) : extractInitiatorUrl(req.initiator)
    parentByUrl.set(url, parentUrl && parentUrl !== url ? parentUrl : '')
  }

  let bestChain = []
  const memo = new Map()
  const visiting = new Set()

  /** 递归回溯某个 URL 的依赖链，遇环时截断。 */
  function resolveChain(url) {
    if (memo.has(url)) {
      return memo.get(url)
    }
    if (visiting.has(url)) {
      return [url]
    }
    visiting.add(url)
    const parent = parentByUrl.get(url) || ''
    const chain = parent && parentByUrl.has(parent)
      ? [...resolveChain(parent), url]
      : [url]
    visiting.delete(url)
    memo.set(url, chain)
    return chain
  }

  for (const url of parentByUrl.keys()) {
    const chain = resolveChain(url)
    if (chain.length > bestChain.length) {
      bestChain = chain
    }
  }

  return {
    depth: bestChain.length,
    chain: bestChain,
  }
}

/**
 * 计算数值数组的中位数。
 * @param {number[]} values 数值列表
 * @returns {number | null} 中位数；空列表返回 null
 */
function median(values) {
  if (!values.length) {
    return null
  }
  const sorted = [...values].sort((a, b) => a - b)
  const mid = Math.floor(sorted.length / 2)
  return sorted.length % 2 === 0
    ? (sorted[mid - 1] + sorted[mid]) / 2
    : sorted[mid]
}

/**
 * 汇总多轮冷启动探针结果，并生成符合阶段 0 口径的单行逐轮 Markdown 表格。
 * @param {Array<Record<string, any>>} runs 各轮测试结果
 * @param {Record<string, string>} [meta] 版本、快照、网络说明
 * @returns {{ stats: Record<string, any>, markdown: string }} 统计摘要与 Markdown 文本
 */
export function summarizeProbeRuns(runs, meta = {}) {
  const versionLabel = meta.versionLabel || 'unknown'
  const snapshotLabel = meta.snapshotLabel || 'unknown'
  const networkLabel = meta.networkLabel || 'direct'
  const completedRuns = runs.filter(run => run.status === 'ok')
  const timedOutRuns = runs.filter(run => run.status !== 'ok')

  const firstPaintMedianMs = median(completedRuns.map(run => run.titleVisibleMs))
  const jsCssCountMedian = median(completedRuns.map(run => run.jsCssRequestCount))
  const jsCssBytesMedian = median(completedRuns.map(run => run.jsCssEncodedBytes))
  const exportFirstOpenMedianMs = median(
    completedRuns.map(run => run.exportFirstOpenMs).filter(value => typeof value === 'number'),
  )

  const lines = [
    '| 版本 | 内容快照 | 网络 | 标题可见时间或超时 | 首屏 JS、CSS 请求数与字节 | 最慢请求 | 首次可操作时间 |',
    '| --- | --- | --- | --- | --- | --- | --- |',
  ]

  for (const run of runs) {
    const timingCell = run.status === 'ok'
      ? `${Math.round(run.titleVisibleMs)} ms`
      : `超时 (>= ${Math.round(run.timeoutMs || run.elapsedMs || 0)} ms)`
    const assetCell = `${run.jsCssRequestCount} req / ${run.jsCssEncodedBytes} B`
    const slowestCell = run.slowestRequest
      ? `${sanitizeProbeUrl(run.slowestRequest.url)} (${Math.round(run.slowestRequest.durationMs)} ms)`
      : '-'
    const interactiveCell = typeof run.exportFirstOpenMs === 'number'
      ? `导出弹窗 ${Math.round(run.exportFirstOpenMs)} ms`
      : (run.interactiveNote || '-')
    lines.push(
      `| ${versionLabel} | ${snapshotLabel} | ${networkLabel} | ${timingCell} | ${assetCell} | ${slowestCell} | ${interactiveCell} |`,
    )
  }

  return {
    stats: {
      totalRuns: runs.length,
      completedCount: completedRuns.length,
      timedOutCount: timedOutRuns.length,
      firstPaintMedianMs,
      jsCssCountMedian,
      jsCssBytesMedian,
      exportFirstOpenMedianMs,
    },
    markdown: lines.join('\n'),
  }
}

/**
 * 解析探针 CLI 参数。
 * @param {string[]} argv 命令行参数列表（不含 node 与脚本路径）
 * @returns {Record<string, any>} 解析后的参数对象
 */
export function parseProbeCliArgs(argv) {
  const options = {
    url: '',
    runs: 5,
    timeoutMs: 150000,
    iframeSelector: 'iframe#preview',
    titleSelector: 'h1, h2',
    expectedTitle: '',
    entryModule: '',
    networkProfile: 'none',
    downloadKbps: 0,
    uploadKbps: 0,
    latencyMs: 0,
    versionLabel: 'candidate',
    snapshotLabel: 'oci-demo',
    networkLabel: '',
    outDir: '',
    checkExportFirstOpen: false,
    help: false,
  }

  for (let index = 0; index < argv.length; index += 1) {
    const arg = argv[index]
    const next = () => argv[++index] ?? ''
    switch (arg) {
      case '--help':
      case '-h':
        options.help = true
        break
      case '--url':
        options.url = next()
        break
      case '--runs':
        options.runs = Math.max(1, Number.parseInt(next(), 10) || 5)
        break
      case '--timeout-ms':
        options.timeoutMs = Math.max(1000, Number.parseInt(next(), 10) || 150000)
        break
      case '--iframe-selector':
        options.iframeSelector = next() || 'iframe#preview'
        break
      case '--title-selector':
        options.titleSelector = next() || 'h1, h2'
        break
      case '--expected-title':
        options.expectedTitle = next()
        break
      case '--entry-module':
        options.entryModule = next()
        break
      case '--network-profile':
        options.networkProfile = next() || 'none'
        break
      case '--download-kbps':
        options.downloadKbps = Number(next()) || 0
        break
      case '--upload-kbps':
        options.uploadKbps = Number(next()) || 0
        break
      case '--latency-ms':
        options.latencyMs = Number(next()) || 0
        break
      case '--version-label':
        options.versionLabel = next() || 'candidate'
        break
      case '--snapshot-label':
        options.snapshotLabel = next() || 'oci-demo'
        break
      case '--network-label':
        options.networkLabel = next()
        break
      case '--out-dir':
        options.outDir = next()
        break
      case '--check-export-first-open':
        options.checkExportFirstOpen = true
        break
      default:
        throw new Error(`未知参数：${arg}`)
    }
  }

  if (!options.networkLabel) {
    options.networkLabel = options.networkProfile !== 'none'
      ? options.networkProfile
      : (options.downloadKbps > 0 ? `${options.downloadKbps}kbps` : 'direct')
  }
  return options
}

/** 打印 CLI 使用说明。 */
function printHelp() {
  console.log([
    '用法: node scripts/testing/preview-cold-start-probe.mjs --url <预览入口URL> [选项]',
    '',
    '选项:',
    '  --url <url>                 可信宿主页或直接预览 URL（必填）',
    '  --runs <n>                  连续冷启动轮数，默认 5',
    '  --timeout-ms <ms>           单轮等待标题可见超时，默认 150000',
    '  --iframe-selector <css>     预览 iframe 选择器，默认 iframe#preview',
    '  --title-selector <css>      首屏标题选择器，默认 "h1, h2"',
    '  --expected-title <text>     期望标题包含的文本（可选）',
    '  --entry-module <path>       入口页面模块逻辑路径（如 src/views/Welcome.vue）',
    '  --network-profile <name>    none | fast-3g | slow-4g，默认 none',
    '  --download-kbps <kbps>      自定义下行带宽（kbps）',
    '  --upload-kbps <kbps>        自定义上行带宽（kbps）',
    '  --latency-ms <ms>           自定义额外 RTT 延迟（ms）',
    '  --version-label <label>     版本标签（写入汇总表）',
    '  --snapshot-label <label>    内容快照标签（写入汇总表）',
    '  --network-label <label>     网络标签（写入汇总表）',
    '  --out-dir <dir>             报告与截图输出目录，默认 .tmp/preview-cold-start-probe/<ts>',
    '  --check-export-first-open   首屏后点击导出按钮并记录首次打开弹窗耗时',
    '  --help, -h                  显示本帮助',
  ].join('\n'))
}

/**
 * 解析当前轮次生效的 CDP 网络限速配置。
 * @param {Record<string, any>} options CLI 参数
 * @returns {{downloadKbps: number, uploadKbps: number, latencyMs: number} | null} 限速配置
 */
function resolveNetworkCondition(options) {
  if (options.downloadKbps > 0 || options.uploadKbps > 0 || options.latencyMs > 0) {
    return {
      downloadKbps: options.downloadKbps || 4000,
      uploadKbps: options.uploadKbps || 1500,
      latencyMs: options.latencyMs || 0,
    }
  }
  return NETWORK_PROFILES[options.networkProfile] || null
}

/**
 * 在目标页面内轮询等待可见、非空且尺寸非零的标题元素。
 * @param {import('@playwright/test').Page} page Playwright Page 实例
 * @param {Record<string, any>} options CLI 参数
 * @returns {Promise<{visibleMs: number, titleText: string}>} 耗时与命中的标题文本
 */
async function waitForTitleVisible(page, options, startedAt) {
  const deadline = startedAt + options.timeoutMs
  while (Date.now() < deadline) {
    const iframeCount = await page.locator(options.iframeSelector).count().catch(() => 0)
    const root = iframeCount > 0 ? page.frameLocator(options.iframeSelector) : page
    const match = await root.locator(options.titleSelector).evaluateAll((nodes, expected) => {
      for (const node of nodes) {
        const text = (node.textContent || '').trim()
        if (!text) continue
        if (expected && !text.includes(expected)) continue
        const style = window.getComputedStyle(node)
        const rect = node.getBoundingClientRect()
        if (style.visibility !== 'hidden' && style.display !== 'none' && style.opacity !== '0' && rect.width > 0 && rect.height > 0) {
          return { text, width: rect.width, height: rect.height }
        }
      }
      return null
    }, options.expectedTitle).catch(() => null)

    if (match) {
      return { visibleMs: Date.now() - startedAt, titleText: match.text }
    }
    await new Promise(resolveDelay => setTimeout(resolveDelay, 100))
  }
  throw new Error('COLD_START_TITLE_TIMEOUT')
}

/**
 * 读取预览目标帧中的公开非敏感固定样本元数据。
 * @param {import('@playwright/test').Page} page Playwright Page 实例
 * @param {Record<string, any>} options CLI 参数
 * @param {Record<string, string> | null} iframeResponseHeaders 已脱敏的 iframe 响应头
 * @returns {Promise<{menuMode: string|null, defaultTheme: string|null, entryRoute: string|null, runtimeVersionFingerprint: string|null}>} 固定样本元数据
 */
async function collectSampleMetadata(page, options, iframeResponseHeaders) {
  let targetFrame = page.mainFrame()
  try {
    const iframeHandle = await page.locator(options.iframeSelector).first().elementHandle()
    const contentFrame = await iframeHandle?.contentFrame()
    if (contentFrame) {
      targetFrame = contentFrame
    }
  } catch {
    // 退回主帧读取
  }

  const runtimeMeta = await targetFrame.evaluate(() => {
    const preloaded = window.__RUNTIME_PRELOADED_CONFIG__
    const previewCtx = window.__RUNTIME_PREVIEW_CONTEXT__
    return {
      menuMode: preloaded?.app?.app?.features?.menuMode ?? null,
      defaultTheme: preloaded?.themes?.default?.theme ?? null,
      entryRoute: previewCtx?.entryDescriptor?.route ?? null,
    }
  }).catch(() => ({
    menuMode: null,
    defaultTheme: null,
    entryRoute: null,
  }))

  return {
    ...runtimeMeta,
    runtimeVersionFingerprint: iframeResponseHeaders?.['x-runtime-version-fingerprint'] ?? null,
  }
}

/**
 * 采集单轮冷启动样本。
 * @param {number} runIndex 轮次编号（从 1 开始）
 * @param {Record<string, any>} options CLI 参数
 * @param {string} outDir 输出目录
 * @returns {Promise<Record<string, any>>} 单轮采样结果
 */
async function executeProbeRun(runIndex, options, outDir) {
  const browser = await chromium.launch({ headless: true })
  const browserVersion = browser.version()
  const viewport = '1440x900'
  const requestMap = new Map()
  let hostTtfbMs = null
  let iframeResponseHeaders = null
  let status = 'ok'
  let titleVisibleMs = null
  let titleText = ''
  let exportFirstOpenMs = null
  let interactiveNote = ''

  try {
    const context = await browser.newContext({
      viewport: { width: 1440, height: 900 },
      serviceWorkers: 'block',
    })
    const page = await context.newPage()
    const condition = resolveNetworkCondition(options)
    const attachedFrames = new WeakSet()
    let sessionSeq = 0
    let cutoffFrozen = false

    /**
     * 为指定 Frame 挂载独立的 CDP 网络采集与限速会话；同进程子帧会抛出复用父会话异常，静默忽略即可。
     * @param {import('@playwright/test').Frame} frame 目标 Frame
     * @param {string} sessionTag 会话前缀，避免跨进程会话间 requestId 冲突
     */
    async function attachNetworkSession(frame, sessionTag) {
      if (attachedFrames.has(frame)) {
        return
      }
      attachedFrames.add(frame)
      try {
        const cdp = await context.newCDPSession(frame)
        await cdp.send('Network.enable')
        if (condition) {
          await cdp.send('Network.emulateNetworkConditions', {
            offline: false,
            downloadThroughput: (condition.downloadKbps * 1024) / 8,
            uploadThroughput: (condition.uploadKbps * 1024) / 8,
            latency: condition.latencyMs,
          })
        }

        cdp.on('Network.requestWillBeSent', (event) => {
          if (cutoffFrozen) return
          const key = `${sessionTag}:${event.requestId}`
          requestMap.set(key, {
            requestId: key,
            url: event.request.url,
            sanitizedUrl: sanitizeProbeUrl(event.request.url),
            method: event.request.method,
            initiatorUrl: extractInitiatorUrl(event.initiator),
            startedAtMs: event.timestamp * 1000,
            ttfbMs: null,
            finishedAtMs: null,
            durationMs: null,
            encodedDataLength: 0,
            mimeType: '',
            protocol: '',
            status: null,
            completed: false,
          })
        })

        cdp.on('Network.responseReceived', (event) => {
          if (cutoffFrozen) return
          const record = requestMap.get(`${sessionTag}:${event.requestId}`)
          if (!record) return
          const responseTimeMs = event.timestamp * 1000
          record.ttfbMs = Math.max(0, responseTimeMs - record.startedAtMs)
          record.mimeType = event.response.mimeType || ''
          record.protocol = event.response.protocol || ''
          record.status = event.response.status
          if (hostTtfbMs === null && event.type === 'Document') {
            hostTtfbMs = record.ttfbMs
          }
          if (event.type === 'Document' && event.response.url.includes('__preview')) {
            iframeResponseHeaders = sanitizeProbeHeaders(event.response.headers)
          }
        })

        cdp.on('Network.loadingFinished', (event) => {
          if (cutoffFrozen) return
          const record = requestMap.get(`${sessionTag}:${event.requestId}`)
          if (!record) return
          record.finishedAtMs = event.timestamp * 1000
          record.durationMs = Math.max(0, record.finishedAtMs - record.startedAtMs)
          record.encodedDataLength = event.encodedDataLength || 0
          record.completed = true
        })

        cdp.on('Network.loadingFailed', (event) => {
          if (cutoffFrozen) return
          const record = requestMap.get(`${sessionTag}:${event.requestId}`)
          if (!record) return
          record.finishedAtMs = event.timestamp * 1000
          record.durationMs = Math.max(0, record.finishedAtMs - record.startedAtMs)
          record.errorText = event.errorText || 'failed'
        })
      } catch (error) {
        const message = error instanceof Error ? error.message : String(error)
        if (!message.includes('does not have a separate CDP session')) {
          throw error
        }
      }
    }

    await attachNetworkSession(page.mainFrame(), 'main')
    page.on('frameattached', (frame) => {
      void attachNetworkSession(frame, `frame-${++sessionSeq}`)
    })
    page.on('framenavigated', (frame) => {
      void attachNetworkSession(frame, `frame-${++sessionSeq}`)
    })

    const navStartedAt = Date.now()

    await page.goto(options.url, { waitUntil: 'domcontentloaded', timeout: options.timeoutMs })

    try {
      const visible = await waitForTitleVisible(page, options, navStartedAt)
      titleVisibleMs = visible.visibleMs
      titleText = visible.titleText
    } catch (error) {
      if (error instanceof Error && error.message === 'COLD_START_TITLE_TIMEOUT') {
        status = 'timeout'
      } else {
        throw error
      }
    } finally {
      // 在任何交互动作（如首次点击导出）之前冻结首屏瀑布快照。
      cutoffFrozen = true
    }
    const elapsedMs = Date.now() - navStartedAt

    const sampleMetadata = await collectSampleMetadata(page, options, iframeResponseHeaders)
    const screenshotPath = resolve(outDir, `run-${runIndex}-${status}.png`)
    await page.screenshot({ path: screenshotPath }).catch(() => {})

    if (status === 'ok' && options.checkExportFirstOpen) {
      const iframeCount = await page.locator(options.iframeSelector).count().catch(() => 0)
      const root = iframeCount > 0 ? page.frameLocator(options.iframeSelector) : page
      const exportBtn = root.locator('.nav-button--export')
      if (await exportBtn.isVisible().catch(() => false)) {
        const exportStart = Date.now()
        await exportBtn.click()
        await root.locator('[role="dialog"][aria-labelledby="export-dialog-title"]').waitFor({
          state: 'visible',
          timeout: 30000,
        })
        exportFirstOpenMs = Date.now() - exportStart
      } else {
        interactiveNote = '未找到导出按钮'
      }
    }

    const waterfall = []
    const inFlight = []
    const byCategory = {}
    let jsCssRequestCount = 0
    let jsCssEncodedBytes = 0
    let slowestRequest = null

    for (const req of requestMap.values()) {
      const category = classifyWaterfallRequest(req.url, req.mimeType, options.entryModule)
      const item = {
        url: req.sanitizedUrl,
        category,
        mimeType: req.mimeType,
        protocol: req.protocol,
        status: req.status,
        ttfbMs: req.ttfbMs,
        durationMs: req.durationMs,
        encodedDataLength: req.encodedDataLength,
        initiatorUrl: req.initiatorUrl,
        completed: req.completed,
      }
      if (req.completed) {
        waterfall.push(item)
      } else {
        inFlight.push(item)
      }
      if (isJsOrCssCategory(category, req.mimeType)) {
        jsCssRequestCount += 1
        if (req.completed) {
          jsCssEncodedBytes += req.encodedDataLength
        }
      }
      byCategory[category] = byCategory[category] || { count: 0, encodedBytes: 0 }
      byCategory[category].count += 1
      byCategory[category].encodedBytes += req.encodedDataLength
      if (req.completed && (!slowestRequest || (req.durationMs || 0) > (slowestRequest.durationMs || 0))) {
        slowestRequest = { url: req.sanitizedUrl, durationMs: req.durationMs || 0, category }
      }
    }

    const dependencyChain = computeLongestDependencyChain(waterfall)

    return {
      runIndex,
      status,
      browserVersion,
      viewport,
      sampleMetadata,
      timeoutMs: options.timeoutMs,
      elapsedMs,
      titleVisibleMs,
      titleText,
      hostTtfbMs,
      iframeResponseHeaders,
      jsCssRequestCount,
      jsCssEncodedBytes,
      byCategory,
      slowestRequest,
      longestDependencyDepth: dependencyChain.depth,
      longestDependencyChain: dependencyChain.chain,
      inFlightCount: inFlight.length,
      inFlight,
      exportFirstOpenMs,
      interactiveNote,
      screenshotPath,
    }
  } finally {
    await browser.close()
  }
}

/** CLI 主入口。 */
async function main() {
  const options = parseProbeCliArgs(process.argv.slice(2))
  if (options.help) {
    printHelp()
    return
  }
  if (!options.url) {
    throw new Error('必须通过 --url 指定预览入口 URL，可使用 --help 查看帮助。')
  }

  const stamp = new Date().toISOString().replace(/[:.]/g, '-')
  const outDir = resolve(options.outDir || `.tmp/preview-cold-start-probe/${stamp}`)
  mkdirSync(outDir, { recursive: true })

  const runs = []
  for (let runIndex = 1; runIndex <= options.runs; runIndex += 1) {
    const result = await executeProbeRun(runIndex, options, outDir)
    runs.push(result)
  }

  const summary = summarizeProbeRuns(runs, {
    versionLabel: options.versionLabel,
    snapshotLabel: options.snapshotLabel,
    networkLabel: options.networkLabel,
  })

  const report = {
    generatedAt: new Date().toISOString(),
    targetUrl: sanitizeProbeUrl(options.url),
    browserVersion: runs[0]?.browserVersion ?? null,
    viewport: runs[0]?.viewport ?? '1440x900',
    sampleMetadata: runs[0]?.sampleMetadata ?? null,
    options: { ...options, url: sanitizeProbeUrl(options.url) },
    stats: summary.stats,
    runs,
  }

  writeFileSync(resolve(outDir, 'report.json'), `${JSON.stringify(report, null, 2)}\n`, 'utf8')
  writeFileSync(resolve(outDir, 'summary.md'), `${summary.markdown}\n`, 'utf8')
  console.log(summary.markdown)
  console.log(`\n报告已写入：${outDir}`)
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  main().catch((error) => {
    console.error(error instanceof Error ? error.message : String(error))
    process.exitCode = 1
  })
}
