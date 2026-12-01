/**
 * 文件用途：在镜像或发布打包阶段按当前 Runtime 版本预打包生产预览壳与共享 Runtime Kit 入口。
 */

import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

import { buildPrebuiltPreviewShellBundle } from '../src/core/plugins/preview-shell-bundle.mjs'

const runtimeRoot = resolve(dirname(fileURLToPath(import.meta.url)), '..')
const result = await buildPrebuiltPreviewShellBundle({ runtimeRoot })
console.log(
  `Built preview shell bundle: ${result.summary.entryFile} `
  + `(preload=${result.summary.preloadCount}, css=${result.summary.cssCount}, `
  + `kit=${result.summary.kitCount}, files=${result.summary.totalFileCount}, `
  + `entryRaw=${result.summary.entryRawBytes} bytes, fingerprint=${result.summary.runtimeVersionFingerprint})`,
)
