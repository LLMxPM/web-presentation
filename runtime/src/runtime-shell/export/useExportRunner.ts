/**
 * 文件用途：封装导出弹窗的任务执行、进度上报、取消与按需服务加载，隔离三种导出服务的分派细节。
 *
 * 取消语义：cancelExport 会推进内部运行序号，在飞的服务加载或调用之后 settle 时被判定为过期并整体丢弃 ——
 * 既不注入路由或启动未开始的服务，也不覆盖已写入的取消结果或补发 export-complete / export-error。
 */

import { ref } from 'vue'
import { useRouter, type Router } from 'vue-router'
import type { ExportMode, ExportProgress } from '@/core/types/export-common'
import type { ExportMethod, ExportOptions } from '@/core/types/pdf-export'
import type { PptxExportOptions } from '@/core/types/pptx-export'
import type { DialogExportMethod, DialogExportResult } from './export-dialog-types'

/**
 * 一次导出请求的输入。
 */
export interface ExportRunRequest {
  /** 导出方式 */
  method: DialogExportMethod
  /** 导出范围 */
  mode: ExportMode
  /** 用户自定义文件名，留空时由各服务按标题与时间戳生成 */
  filename?: string
}

/**
 * 运行事件回调；被取消或被新任务取代的过期运行不会触发任何回调。
 */
export interface ExportRunListener {
  /** 任务已发起 */
  onStart?: () => void
  /** 任务成功完成 */
  onComplete?: (result: DialogExportResult) => void
  /** 任务失败 */
  onError?: (error: Error) => void
}

/** 单次导出调用签名；进度回调只有逐页导出的服务会真正触发。 */
type ExportInvoker = (
  request: ExportRunRequest,
  onProgress: (progress: ExportProgress) => void,
) => Promise<DialogExportResult>

/**
 * 单个导出方式的统一运行时适配器，按需动态导入后构造。
 */
export interface ExportServiceAdapter {
  /** 为导出服务注入当前路由实例 */
  setRouter: (router: Router) => void
  /** 按范围发起导出 */
  invoke: (
    mode: ExportMode,
    request: ExportRunRequest,
    onProgress: (progress: ExportProgress) => void,
  ) => Promise<DialogExportResult>
  /** 取消正在进行的导出 */
  cancel: () => void
}

/** 各导出方式的按需加载器表；不得缓存失败结果，确保首次导入失败后可重试。 */
export type ExportServiceLoaders = Record<DialogExportMethod, () => Promise<ExportServiceAdapter>>

/** 运行器可选配置，主要用于测试注入受控的动态加载器。 */
export interface UseExportRunnerOptions {
  /** 覆盖默认按需导入表 */
  serviceLoaders?: Partial<ExportServiceLoaders>
}

const EMPTY_PROGRESS: ExportProgress = {
  current: 0,
  total: 0,
  percentage: 0,
  currentPageTitle: '',
  currentPageRoute: '',
}

/**
 * 构造 PDF 与浏览器打印服务共用的导出参数。
 * @param request 导出请求
 * @param method PDF 侧的生成方式
 * @returns PDF 导出参数
 */
function toPdfOptions(request: ExportRunRequest, method: ExportMethod): ExportOptions {
  return {
    mode: request.mode,
    method,
    filename: request.filename,
  }
}

/**
 * 构造 PPTX 导出参数。
 * @param request 导出请求
 * @returns PPTX 导出参数
 */
function toPptxOptions(request: ExportRunRequest): PptxExportOptions {
  return {
    mode: request.mode,
    filename: request.filename,
  }
}

/** 默认按需导入实现：使用字面量 import() 供 Vite 独立分包，并在每次调用时按需加载。 */
const DEFAULT_EXPORT_SERVICE_LOADERS: ExportServiceLoaders = {
  'pptx-editable': async () => {
    const { pptxExportService } = await import('@/core/services/PPTXExportService')
    const runners: Record<ExportMode, ExportInvoker> = {
      current: request => pptxExportService.exportCurrentPage(toPptxOptions(request)),
      all: (request, onProgress) => pptxExportService.exportAllPages(toPptxOptions(request), onProgress),
    }
    return {
      setRouter: router => pptxExportService.setRouter(router),
      invoke: (mode, request, onProgress) => runners[mode](request, onProgress),
      cancel: () => pptxExportService.cancelExport(),
    }
  },
  'browser-print': async () => {
    const { browserPrintService } = await import('@/core/services/BrowserPrintService')
    const runners: Record<ExportMode, ExportInvoker> = {
      current: request => browserPrintService.printCurrentPage(toPdfOptions(request, 'browser-print')),
      all: (request, onProgress) => browserPrintService.printAllPages(toPdfOptions(request, 'browser-print'), onProgress),
    }
    return {
      setRouter: router => browserPrintService.setRouter(router),
      invoke: (mode, request, onProgress) => runners[mode](request, onProgress),
      cancel: () => browserPrintService.cancelPrint(),
    }
  },
  'canvas-pdf': async () => {
    const { pdfExportService } = await import('@/core/services/PDFExportService')
    const runners: Record<ExportMode, ExportInvoker> = {
      current: request => pdfExportService.exportCurrentPage(toPdfOptions(request, 'canvas-pdf')),
      all: (request, onProgress) => pdfExportService.exportAllPages(toPdfOptions(request, 'canvas-pdf'), onProgress),
    }
    return {
      setRouter: router => pdfExportService.setRouter(router),
      invoke: (mode, request, onProgress) => runners[mode](request, onProgress),
      cancel: () => pdfExportService.cancelExport(),
    }
  },
}

/**
 * 构造失败结果。
 * @param method 导出方式
 * @param message 失败原因
 * @returns 弹窗可直接展示的失败结果
 */
function buildFailureResult(method: DialogExportMethod, message: string): DialogExportResult {
  const failure = {
    success: false,
    taskId: '',
    filename: '',
    pageCount: 0,
    duration: 0,
    error: message,
  }

  // PPTX 结果的 method 是字面量 'pptx-editable'，与 PDF/打印的 ExportMethod 不互相兼容，必须分别收窄。
  return method === 'pptx-editable'
    ? { ...failure, method: 'pptx-editable' }
    : { ...failure, method }
}

/**
 * 导出运行器：持有导出态、进度与结果，在用户发起导出时按所选方式按需导入对应服务并注入当前路由。
 * @param listener 运行事件回调
 * @param options 运行器选项
 * @returns 导出态与执行、取消、重置入口
 */
export function useExportRunner(
  listener: ExportRunListener = {},
  options: UseExportRunnerOptions = {},
) {
  const router = useRouter()
  const isExporting = ref(false)
  const exportResult = ref<DialogExportResult | null>(null)
  const progress = ref<ExportProgress>({ ...EMPTY_PROGRESS })

  const serviceLoaders: ExportServiceLoaders = {
    ...DEFAULT_EXPORT_SERVICE_LOADERS,
    ...options.serviceLoaders,
  }

  /** 单调递增的运行序号；取消或发起新任务都会推进它，用于识别并丢弃迟到的加载或 settle 结果。 */
  let activeRunId = 0
  /** 当前已导入并启动的服务取消函数；仍在模块加载阶段时为 null，避免取消动作反而触发导入。 */
  let activeCanceller: (() => void) | null = null

  /**
   * 清空上一次运行的结果与进度，回到可再次发起导出的状态。
   */
  function resetRun(): void {
    exportResult.value = null
    progress.value = { ...EMPTY_PROGRESS }
  }

  /**
   * 发起一次导出；同一时刻只允许一个运行，重复调用直接忽略。
   * @param request 导出请求
   */
  async function startExport(request: ExportRunRequest): Promise<void> {
    if (isExporting.value) {
      return
    }

    const runId = ++activeRunId
    activeCanceller = null
    isExporting.value = true
    exportResult.value = null
    listener.onStart?.()

    try {
      const adapter = await serviceLoaders[request.method]()
      // 导入期间如果已取消或被新任务取代，不得注入 router 或启动过期服务。
      if (runId !== activeRunId) {
        return
      }

      adapter.setRouter(router)
      activeCanceller = adapter.cancel

      const result = await adapter.invoke(request.mode, request, data => {
        if (runId === activeRunId) {
          progress.value = data
        }
      })

      if (runId !== activeRunId) {
        return
      }

      exportResult.value = result
      listener.onComplete?.(result)
    } catch (error) {
      if (runId !== activeRunId) {
        return
      }

      const normalized = error instanceof Error ? error : new Error('导出失败')
      exportResult.value = buildFailureResult(request.method, normalized.message)
      listener.onError?.(normalized)
    } finally {
      // 过期运行的 finally 不得回写运行态：取消路径已经把 isExporting 置回 false。
      if (runId === activeRunId) {
        activeCanceller = null
        isExporting.value = false
      }
    }
  }

  /**
   * 取消当前导出，并让在飞的服务加载或执行结果整体作废。
   * @param method 正在执行的导出方式
   */
  function cancelExport(method: DialogExportMethod): void {
    if (!isExporting.value) {
      return
    }

    const cancelActive = activeCanceller
    activeCanceller = null
    activeRunId += 1
    isExporting.value = false
    exportResult.value = buildFailureResult(method, '用户取消导出')
    cancelActive?.()
  }

  return {
    isExporting,
    exportResult,
    progress,
    startExport,
    cancelExport,
    resetRun,
  }
}
