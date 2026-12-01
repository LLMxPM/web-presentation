/**
 * 文件用途：为 `preview-shell-bundle.mjs` 提供 TypeScript 模块类型声明。
 */

export const PREVIEW_SHELL_BUNDLE_PREFIX: string
export const PREVIEW_SHELL_BUNDLE_DIR: string
export const PREVIEW_SHELL_BUNDLE_MANIFEST_NAME: string
export const PREVIEW_SHELL_BUNDLE_FORMAT_VERSION: number

export interface PreviewShellBundleFileMeta {
  sha256: string
  bytes: number
  contentType: string
}

export interface PreviewShellBundleFileEntry extends PreviewShellBundleFileMeta {
  relativePath: string
  absPath: string
}

export interface PreviewShellBundleManifest {
  formatVersion: number
  runtimeKitVersion: string
  runtimeBuildId: string
  runtimeVersionFingerprint: string
  entryFile: string
  entryPreloadFiles: string[]
  entryCssFiles: string[]
  sharedEntries: {
    vue: string
    vueRouter: string
    sfcRuntime: string
  }
  kitEntries: Record<string, string>
  files: Record<string, PreviewShellBundleFileMeta>
}

export interface PreviewShellBundle extends PreviewShellBundleManifest {
  fileMap: Map<string, PreviewShellBundleFileEntry>
}

export interface BuildPrebuiltPreviewShellBundleResult {
  manifest: PreviewShellBundleManifest
  outDir: string
  summary: {
    entryFile: string
    preloadCount: number
    cssCount: number
    kitCount: number
    totalFileCount: number
    entryRawBytes: number
    runtimeVersionFingerprint: string
  }
}

export function isPreviewShellBundleEnabled(rawValue?: string | boolean | null): boolean

export function resolvePreviewShellRuntimeIdentity(
  runtimeRoot: string,
  overrides?: {
    runtimeBuildId?: string
    runtimeVersionFingerprint?: string
  },
): {
  runtimeKitVersion: string
  runtimeBuildId: string
  runtimeVersionFingerprint: string
}

export function resolvePrebuiltBundleContentType(fileName: string): string

export function buildPrebuiltPreviewShellBundle(params: {
  runtimeRoot: string
  outDir?: string
  runtimeBuildId?: string
  runtimeVersionFingerprint?: string
}): Promise<BuildPrebuiltPreviewShellBundleResult>

export function loadPrebuiltPreviewShellBundle(
  runtimeRoot: string,
  expectedFingerprint: string,
): PreviewShellBundle | null

export function rewritePrebundledRemoteModuleCode(
  code: string,
  options: {
    basePath?: string
    sfcRuntimePath: string
  },
): string
