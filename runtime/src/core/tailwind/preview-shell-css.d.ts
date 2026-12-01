/**
 * 文件用途：为 preview-shell-css.mjs 提供 TypeScript 类型声明。
 */

import type { Plugin } from 'postcss'

export const PREVIEW_SHELL_CSS_PREFIX = '/__preview-shell/'
export const PREVIEW_SHELL_CSS_ARTIFACT_DIR = '.preview-shell-css'
export const PREVIEW_SHELL_CSS_MANIFEST_NAME = 'manifest.json'

export interface PreviewShellCssAsset {
  hash: string
  fileName: string
  hrefPath: string
  css: string
  rawBytes: number
}

export function buildPreviewShellSafelist(): string[]
export function createCssMinifyPlugin(): Plugin
export function computePreviewShellCssHash(css: string): string
export function buildPreviewShellStylesheetHref(assetBase: string, hrefPath: string): string
export function compilePreviewShellCss(params: {
  runtimeRoot: string
  mode?: 'full' | 'narrow'
}): Promise<PreviewShellCssAsset>
export function loadPrebuiltPreviewShellCss(runtimeRoot: string): PreviewShellCssAsset | null
export function writePrebuiltPreviewShellCss(
  runtimeRoot: string,
  options?: { mode?: 'full' | 'narrow' },
): Promise<PreviewShellCssAsset>
