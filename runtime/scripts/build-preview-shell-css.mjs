/** 文件用途：在镜像或发布打包阶段预生成带内容哈希的预览壳压缩样式表。 */

import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

import { writePrebuiltPreviewShellCss } from '../src/core/tailwind/preview-shell-css.mjs'

const runtimeRoot = resolve(dirname(fileURLToPath(import.meta.url)), '..')
const asset = await writePrebuiltPreviewShellCss(runtimeRoot)
console.log(`Built preview shell CSS: ${asset.fileName} (${asset.rawBytes} bytes)`)
