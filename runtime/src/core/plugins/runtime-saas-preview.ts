/**
 * 文件用途：提供无状态预览入口、PreviewContextToken 验签、artifact 预加载与远程虚拟模块解析能力。
 */

import { readFile } from 'node:fs/promises'
import { posix } from 'path'
import { createRemoteJWKSet, jwtVerify, type JWTPayload } from 'jose'
import type { Plugin, ViteDevServer } from 'vite'
import { isForbiddenSceneImport, SCENE_GSAP_IMPORT_MESSAGE } from '../shared/scene-authoring-policy'

import {
  DEFAULT_PREVIEW_TAILWIND_PATH,
  buildPreviewTailwindCacheSignature,
  buildPreviewTailwindStylesheetHref,
  collectPreviewTailwindSources,
  compilePreviewTailwindUtilities,
  normalizePreviewTailwindEndpointPath,
} from '../tailwind/preview-tailwind'
import {
  PREVIEW_SHELL_CSS_PREFIX,
  buildPreviewShellStylesheetHref,
  compilePreviewShellCss,
  loadPrebuiltPreviewShellCss,
  type PreviewShellCssAsset,
} from '../tailwind/preview-shell-css.mjs'
import {
  buildRemoteModuleId,
  attachRemoteModulePreviewToken,
  isPreviewEntryModuleRequest,
  isBuiltinLocalViewPath,
  isRuntimeLocalPublicModulePath,
  normalizeRuntimeModulePath,
  parseRemoteModuleId,
  resolvePreviewAssetBaseAuth,
  RUNTIME_SNAPDOM_RESOURCE_PROXY_PATH,
  type ComponentPreviewMode,
  type PreviewKind,
  type PreviewScopeType,
  type RuntimePreloadedConfigBundle,
  type RuntimePreviewArtifactManifest,
  type RuntimePreviewContext,
  type RuntimePreviewEntryDescriptor,
} from '../shared/runtime-preview'
import {
  assertRuntimeKitImportAllowed,
  createRuntimeKitGateFromModuleResolver,
  normalizeRuntimeKitImportPath,
  normalizeRuntimeLocalModulePath,
  type RuntimeKitImportGate,
} from '../shared/runtime-kit-import-gate'
import {
  buildSnapdomProxyFetchHeaders,
  inferContentTypeFromUrl,
  isAllowedSnapdomProxyResourceUrl,
  isHttpUrl,
  resolveSnapdomProxySourceUrl,
} from './runtime-snapdom-resource-proxy'
import {
  PreviewServiceTokenError,
  redactJwtForLog,
  resolveRuntimeServiceToken,
  type ServiceTokenCache,
  type ServiceTokenCacheEntry,
} from './runtime-preview-service-token'
import {
  buildPreviewCacheKey,
  PreviewBoundedCache,
  PREVIEW_CACHE_IDENTITY_MANIFEST,
  PREVIEW_CACHE_IDENTITY_PREVIEW_TOKEN,
} from './runtime-preview-cache'
import { isRuntimeAccessLogEnabled, logRuntimeServer } from '../utils/runtime-logger'
import { recordRuntimeWorkload } from './runtime-capacity'
import {
  assertExpectedRuntimeFingerprint,
  formatRuntimeVersionFingerprint,
} from './runtime-health'
import { runWithPreviewBudget, RuntimeViteTaskSchedulerError } from './runtime-preview-scheduler'
import { assertRuntimeVersion, withRuntimeVersionBase } from './runtime-version-identity'
import { prepareRemoteSfcSubrequest } from './runtime-remote-sfc'
import { stripRuntimeRequestBase as stripBasePath } from './runtime-request-path'
import { buildPreviewErrorDocument } from './runtime-preview-error-page'
import {
  PREVIEW_SHELL_BUNDLE_PREFIX,
  isPreviewShellBundleEnabled,
  loadPrebuiltPreviewShellBundle,
  rewritePrebundledRemoteModuleCode,
  type PreviewShellBundle,
} from './preview-shell-bundle.mjs'

interface RuntimeSaaSPreviewOptions {
  previewPath?: string
  previewTailwindPath?: string
  previewHeaderName?: string
  previewAssetBaseHeaderName?: string
  serviceTokenHeaderName?: string
  jwksUrl?: string
  previewAudience?: string
  backendApiBaseUrl?: string
  jwksTimeoutMs?: number
  backendRequestTimeoutMs?: number
  loadPreviewShellCss?: () => Promise<PreviewShellCssAsset>
  loadPreviewShellBundle?: () => PreviewShellBundle | null
}

interface PreviewTokenClaims extends JWTPayload {
  sub: string
  tenant_id: string
  artifact_id: string
  preview_kind: PreviewKind
  scope_type: PreviewScopeType
  workspace_id: string
  project_id?: string
  entry_descriptor: RuntimePreviewEntryDescriptor
  asset_base_url: string
  asset_base_url_auth?: string
  trace_id: string
  component_preview_mode?: ComponentPreviewMode
  component_source?: 'workspace_component' | 'runtime_kit'
  component_code?: string
  component_version_no?: number
  runtime_kit_component_name?: string
  runtime_kit_manifest_version?: string
  asset_id?: string
  jti: string
}

const DEFAULT_PREVIEW_PATH = '/__preview'
const DEFAULT_PREVIEW_HEADER = 'x-runtime-preview-context'
const DEFAULT_PREVIEW_ASSET_BASE_HEADER = 'x-runtime-public-base-url'
const DEFAULT_RUNTIME_SERVICE_TOKEN_HEADER = 'x-runtime-service-token'
const DEFAULT_PREVIEW_AUDIENCE = 'runtime-preview'
const DEFAULT_JWKS_TIMEOUT_MS = 5000
const DEFAULT_BACKEND_REQUEST_TIMEOUT_MS = 10000
const DISALLOWED_REMOTE_IMPORT_PREFIX = '\0runtime-preview-disallowed:'
const PREVIEW_CACHE_IDENTITY_PREBUNDLE = 'prebundle-eligible'
const PREBUNDLE_ELIGIBLE_PREVIEW_KINDS: ReadonlySet<PreviewKind> = new Set(['project', 'page', 'component', 'asset'])

/**
 * 无状态 SaaS 预览插件：
 * 1. 仅在 Vite serve 下生效；
 * 2. 对 HTML 入口执行 PreviewContextToken 验签与 artifact 预加载；
 * 3. 远程模块加载只依赖 `artifactId + ctx token`；
 * 4. 不再通过 Backend 恢复 preview session。
 */
export default function runtimeSaaSPreview(options: RuntimeSaaSPreviewOptions = {}): Plugin {
  const previewPath = options.previewPath || DEFAULT_PREVIEW_PATH
  const previewTailwindPath = normalizePreviewTailwindEndpointPath(options.previewTailwindPath || DEFAULT_PREVIEW_TAILWIND_PATH)
  const previewHeaderName = (options.previewHeaderName || DEFAULT_PREVIEW_HEADER).toLowerCase()
  const previewAssetBaseHeaderName = (
    options.previewAssetBaseHeaderName
    || DEFAULT_PREVIEW_ASSET_BASE_HEADER
  ).toLowerCase()
  const serviceTokenHeaderName = (options.serviceTokenHeaderName || DEFAULT_RUNTIME_SERVICE_TOKEN_HEADER).toLowerCase()
  // 预览侧进程内缓存统一有界（LRU + TTL），键为稳定内容身份，token 只作值。
  // 缓存仅用于提速：副本丢失缓存不影响正确性，artifact 失效时必须显式清理。
  const manifestCache = new PreviewBoundedCache<RuntimePreviewArtifactManifest>()
  const previewTokenCache = new PreviewBoundedCache<string>()
  // 服务令牌缓存只用于加速；缓存缺失/过期时通过内部换票链路恢复，不构成正确性依赖。
  const serviceTokenCache: ServiceTokenCache = new PreviewBoundedCache<ServiceTokenCacheEntry>()
  const tailwindCssCache = new PreviewBoundedCache<string>()
  const kitGateCache = new PreviewBoundedCache<RuntimeKitImportGate>()
  const artifactPrebundleEligibilityCache = new PreviewBoundedCache<boolean>()
  const caches: PreviewCacheBundle = {
    manifestCache,
    previewTokenCache,
    serviceTokenCache,
    tailwindCssCache,
    kitGateCache,
    artifactPrebundleEligibilityCache,
  }
  const jwksTimeoutMs = normalizePositiveInteger(options.jwksTimeoutMs, DEFAULT_JWKS_TIMEOUT_MS)
  const backendRequestTimeoutMs = normalizePositiveInteger(options.backendRequestTimeoutMs, DEFAULT_BACKEND_REQUEST_TIMEOUT_MS)
  let basePath = ''
  let assetBase = ''
  let runtimeRoot = ''
  let cachedShellCssAsset: PreviewShellCssAsset | null = null
  let inflightShellCssPromise: Promise<PreviewShellCssAsset> | null = null
  let cachedShellBundle: PreviewShellBundle | null | undefined

  /** 解析并缓存预览壳压缩 CSS：优先读取构建期磁盘产物，缺失时退回内存编译一次。 */
  async function resolvePreviewShellCss(): Promise<PreviewShellCssAsset> {
    if (cachedShellCssAsset) {
      return cachedShellCssAsset
    }
    if (inflightShellCssPromise) {
      return inflightShellCssPromise
    }
    inflightShellCssPromise = (async () => {
      if (options.loadPreviewShellCss) {
        const asset = await options.loadPreviewShellCss()
        cachedShellCssAsset = asset
        return asset
      }
      const prebuilt = runtimeRoot ? loadPrebuiltPreviewShellCss(runtimeRoot) : null
      if (prebuilt) {
        cachedShellCssAsset = prebuilt
        return prebuilt
      }
      const compiled = await compilePreviewShellCss({ runtimeRoot: runtimeRoot || process.cwd() })
      cachedShellCssAsset = compiled
      return compiled
    })().finally(() => {
      inflightShellCssPromise = null
    })
    return inflightShellCssPromise
  }

  /** 只使用本次模块 ID 携带的票据恢复访问；缓存不能替代验签或 artifact 归属校验。 */
  async function accessRemoteArtifact(artifactId: string, previewToken: string) {
    if (!previewToken) {
      throw new PreviewGatewayError(401, 'PREVIEW_CONTEXT_REQUIRED', '远程模块请求缺少预览上下文令牌。')
    }
    const verified = await verifyPreviewToken(previewToken, {
      jwksUrl: options.jwksUrl || process.env.RUNTIME_PREVIEW_JWKS_URL || '',
      audience: options.previewAudience || process.env.RUNTIME_PREVIEW_TOKEN_AUDIENCE || DEFAULT_PREVIEW_AUDIENCE,
      timeoutMs: jwksTimeoutMs,
    })
    if (verified.publicContext.artifactId !== artifactId) {
      throw new PreviewGatewayError(403, 'ARTIFACT_MISMATCH', '预览 artifact 与远程模块请求不一致。')
    }
    rememberPreviewToken(previewTokenCache, artifactId, previewToken)
    const serviceToken = await ensureRuntimeServiceToken({
      artifactId, previewToken,
      backendApiBaseUrl: options.backendApiBaseUrl || process.env.RUNTIME_BACKEND_API_BASE_URL || '',
      serviceTokenCache, requestTimeoutMs: backendRequestTimeoutMs,
    })
    return {
      verified,
      backendClient: createBackendClient({
        backendApiBaseUrl: options.backendApiBaseUrl || process.env.RUNTIME_BACKEND_API_BASE_URL || '',
        serviceToken, previewToken, requestTimeoutMs: backendRequestTimeoutMs,
      }),
    }
  }

  /** 冷副本凭当前票据恢复不可变快照门禁；每次访问仍独立验签，不依赖 HTML 请求先落到本副本。 */
  async function resolveArtifactKitGate(artifactId: string, previewToken: string): Promise<RuntimeKitImportGate> {
    const { verified, backendClient } = await accessRemoteArtifact(artifactId, previewToken)
    const cacheKey = buildPreviewCacheKey(artifactId, `kit:${verified.publicContext.tenantId}`)
    const cached = kitGateCache.get(cacheKey)
    if (cached) return cached
    const [manifest, bundle] = await Promise.all([
      fetchArtifactManifest(artifactId, backendClient, manifestCache, caches),
      backendClient.fetchConfigBundle(artifactId),
    ])
    assertManifestMatchesContext(manifest, verified.publicContext)
    const gate = createRuntimeKitGateFromModuleResolver(bundle.module_resolver, runtimeRoot)
    kitGateCache.set(cacheKey, gate, { artifactId })
    const prebundleKey = buildPreviewCacheKey(artifactId, PREVIEW_CACHE_IDENTITY_PREBUNDLE)
    if (artifactPrebundleEligibilityCache.get(prebundleKey) === undefined) {
      artifactPrebundleEligibilityCache.set(
        prebundleKey,
        isPrebundleEligiblePreview(verified.publicContext),
        { artifactId },
      )
    }
    return gate
  }

  /** 解析并缓存生产预打包预览壳；环境变量关闭、缺失或校验失败时返回 null。 */
  function resolvePreviewShellBundle(): PreviewShellBundle | null {
    if (!isPreviewShellBundleEnabled()) {
      return null
    }
    if (cachedShellBundle !== undefined) {
      return cachedShellBundle
    }
    if (options.loadPreviewShellBundle) {
      cachedShellBundle = options.loadPreviewShellBundle()
      return cachedShellBundle
    }
    cachedShellBundle = runtimeRoot
      ? loadPrebuiltPreviewShellBundle(runtimeRoot, formatRuntimeVersionFingerprint())
      : null
    return cachedShellBundle
  }

  /** 判断并缓存当前 artifact 是否适用预打包壳，优先复用已验签公开上下文并避免额外 manifest 回源。 */
  async function resolveRemotePrebundleBundle(
    artifactId: string,
    previewToken: string,
    publicContextHint?: RuntimePreviewContext,
  ): Promise<PreviewShellBundle | null> {
    const bundle = resolvePreviewShellBundle()
    if (!bundle) {
      return null
    }
    const cacheKey = buildPreviewCacheKey(artifactId, PREVIEW_CACHE_IDENTITY_PREBUNDLE)
    const cached = artifactPrebundleEligibilityCache.get(cacheKey)
    if (cached !== undefined) {
      return cached ? bundle : null
    }
    if (publicContextHint) {
      const eligible = isPrebundleEligiblePreview(publicContextHint)
      artifactPrebundleEligibilityCache.set(cacheKey, eligible, { artifactId })
      return eligible ? bundle : null
    }
    const { verified } = await accessRemoteArtifact(artifactId, previewToken)
    const eligible = isPrebundleEligiblePreview(verified.publicContext)
    artifactPrebundleEligibilityCache.set(cacheKey, eligible, { artifactId })
    return eligible ? bundle : null
  }

  return {
    name: 'runtime-saas-preview',
    apply: 'serve',
    // 必须先于 Vue resolveId 为子请求补入当前 importer 的 ctx；Vue 会直接接管 ?vue ID。
    enforce: 'pre',

    configResolved(resolvedConfig) {
      runtimeRoot = resolvedConfig.root
      basePath = normalizeBasePath(resolvedConfig.base)
      assetBase = resolvedConfig.server?.origin ? resolvedConfig.server.origin + basePath : basePath
    },

    handleHotUpdate(ctx) {
      const normalized = ctx.file.replace(/\\/g, '/')
      if (
        normalized.endsWith('/src/styles/global.css')
        || normalized.endsWith('/tailwind.config.js')
        || normalized.endsWith('/src/core/tailwind/runtime-safelist.js')
        || normalized.endsWith('/src/core/tailwind/runtime-tailwind-theme.js')
        || normalized.endsWith('/src/core/tailwind/preview-shell-css.mjs')
      ) {
        cachedShellCssAsset = null
      }
    },

    configureServer(server: ViteDevServer) {
      server.middlewares.use(async (req, res, next) => {
        const rawUrl = req.url || ''
        const strippedUrl = stripBasePath(rawUrl, basePath)
        // 模块 HTTP 请求先校验签名版本，避免 Vite 把失配包装成源码编译 500。
        const remote = parseRemoteModuleId(strippedUrl)
        if (remote) {
          try {
            if (!remote.previewToken) {
              throw new PreviewGatewayError(401, 'PREVIEW_CONTEXT_REQUIRED', '缺少预览上下文令牌。')
            }
            const verified = await verifyPreviewToken(remote.previewToken, {
              jwksUrl: options.jwksUrl || process.env.RUNTIME_PREVIEW_JWKS_URL || '',
              audience: options.previewAudience || process.env.RUNTIME_PREVIEW_TOKEN_AUDIENCE || DEFAULT_PREVIEW_AUDIENCE,
              timeoutMs: jwksTimeoutMs,
            })
            if (verified.publicContext.artifactId !== remote.artifactId) {
              throw new PreviewGatewayError(403, 'ARTIFACT_MISMATCH', '预览票据与模块 artifact 不一致。')
            }
            // 已预编译的模块同样需要当前成员的有效换票结果。
            await ensureRuntimeServiceToken({
              artifactId: remote.artifactId, previewToken: remote.previewToken,
              backendApiBaseUrl: options.backendApiBaseUrl || process.env.RUNTIME_BACKEND_API_BASE_URL || '',
              serviceTokenCache, requestTimeoutMs: backendRequestTimeoutMs,
            })
            const prebundle = await resolveRemotePrebundleBundle(
              remote.artifactId,
              remote.previewToken,
              verified.publicContext,
            )
            await prepareRemoteSfcSubrequest(server, strippedUrl)
            if (prebundle) {
              if (req.method && req.method !== 'GET' && req.method !== 'HEAD') {
                res.statusCode = 405
                res.setHeader('Content-Type', 'text/plain; charset=utf-8')
                res.setHeader('Cache-Control', 'no-store')
                res.end('Method Not Allowed')
                return
              }
              const transformed = await server.transformRequest(strippedUrl)
              if (!transformed) {
                res.statusCode = 404
                res.setHeader('Content-Type', 'text/plain; charset=utf-8')
                res.setHeader('Cache-Control', 'no-store')
                res.end('Remote preview module not found')
                return
              }
              const rewritten = rewritePrebundledRemoteModuleCode(transformed.code, {
                basePath,
                sfcRuntimePath: `${PREVIEW_SHELL_BUNDLE_PREFIX}${prebundle.sharedEntries.sfcRuntime}`,
              })
              res.statusCode = 200
              res.setHeader('Content-Type', 'text/javascript; charset=utf-8')
              res.setHeader('Cache-Control', 'no-store')
              res.setHeader('X-Runtime-Version-Fingerprint', formatRuntimeVersionFingerprint())
              res.end(req.method === 'HEAD' ? undefined : rewritten)
              return
            }
          } catch (error) {
            return sendPreviewError(res, error)
          }
        }
        const requestPathname = getPathname(strippedUrl)
        // 优先匹配 `/__preview-shell/bundle/`，避免被前缀相同的 PREVIEW_SHELL_CSS_PREFIX 拦截
        if (requestPathname.startsWith(PREVIEW_SHELL_BUNDLE_PREFIX)) {
          try {
            if (req.method && req.method !== 'GET' && req.method !== 'HEAD') {
              res.statusCode = 405
              res.setHeader('Content-Type', 'text/plain; charset=utf-8')
              res.setHeader('Cache-Control', 'no-store')
              res.end('Method Not Allowed')
              return
            }
            const shellBundle = resolvePreviewShellBundle()
            const relativePath = requestPathname.slice(PREVIEW_SHELL_BUNDLE_PREFIX.length)
            const fileEntry = shellBundle?.fileMap.get(relativePath)
            if (!fileEntry) {
              res.statusCode = 404
              res.setHeader('Content-Type', 'text/plain; charset=utf-8')
              res.setHeader('Cache-Control', 'no-store')
              res.end('Preview shell bundle asset not found')
              return
            }
            const body = req.method === 'HEAD' ? undefined : await readFile(fileEntry.absPath)
            res.statusCode = 200
            res.setHeader('Content-Type', fileEntry.contentType)
            res.setHeader('Cache-Control', 'public, max-age=31536000, immutable')
            res.setHeader('X-Runtime-Version-Fingerprint', formatRuntimeVersionFingerprint())
            res.end(body)
            return
          } catch (error) {
            return sendPreviewError(res, error)
          }
        }
        if (requestPathname.startsWith(PREVIEW_SHELL_CSS_PREFIX)) {
          try {
            if (req.method && req.method !== 'GET' && req.method !== 'HEAD') {
              res.statusCode = 405
              res.setHeader('Content-Type', 'text/plain; charset=utf-8')
              res.setHeader('Cache-Control', 'no-store')
              res.end('Method Not Allowed')
              return
            }
            const shellCssAsset = await resolvePreviewShellCss()
            if (requestPathname !== shellCssAsset.hrefPath) {
              res.statusCode = 404
              res.setHeader('Content-Type', 'text/plain; charset=utf-8')
              res.setHeader('Cache-Control', 'no-store')
              res.end('Preview shell stylesheet not found')
              return
            }
            res.statusCode = 200
            res.setHeader('Content-Type', 'text/css; charset=utf-8')
            res.setHeader('Cache-Control', 'public, max-age=31536000, immutable')
            res.setHeader('X-Runtime-Version-Fingerprint', formatRuntimeVersionFingerprint())
            res.end(req.method === 'HEAD' ? undefined : shellCssAsset.css)
            return
          } catch (error) {
            return sendPreviewError(res, error)
          }
        }

        if (requestPathname === RUNTIME_SNAPDOM_RESOURCE_PROXY_PATH) {
          return handleSnapdomResourceProxyRequest(req, res, {
            strippedUrl,
            jwksUrl: options.jwksUrl || process.env.RUNTIME_PREVIEW_JWKS_URL || '',
            previewAudience: options.previewAudience || process.env.RUNTIME_PREVIEW_TOKEN_AUDIENCE || DEFAULT_PREVIEW_AUDIENCE,
            backendApiBaseUrl: options.backendApiBaseUrl || process.env.RUNTIME_BACKEND_API_BASE_URL || '',
            jwksTimeoutMs,
            backendRequestTimeoutMs,
            manifestCache,
            previewTokenCache,
            serviceTokenCache,
            caches,
          })
        }

        if (getPathname(strippedUrl) === previewTailwindPath) {
          return handlePreviewTailwindCssRequest(req, res, {
            strippedUrl,
            jwksUrl: options.jwksUrl || process.env.RUNTIME_PREVIEW_JWKS_URL || '',
            previewAudience: options.previewAudience || process.env.RUNTIME_PREVIEW_TOKEN_AUDIENCE || DEFAULT_PREVIEW_AUDIENCE,
            backendApiBaseUrl: options.backendApiBaseUrl || process.env.RUNTIME_BACKEND_API_BASE_URL || '',
            jwksTimeoutMs,
            backendRequestTimeoutMs,
            manifestCache,
            previewTokenCache,
            serviceTokenCache,
            tailwindCssCache,
            caches,
          })
        }

        if (getPathname(strippedUrl) !== previewPath) {
          return next()
        }

        const requestStartedAt = Date.now()
        let previewArtifactId = String(req.headers['x-runtime-preview-artifact-id'] || '')
        try {
          // 版本指纹强制：请求方声明期望副本版本时不匹配直接拒绝，避免 HTML/模块混用。
          const localFingerprint = formatRuntimeVersionFingerprint()
          assertExpectedRuntimeFingerprint(req.headers, localFingerprint)
          // preview 执行预算：HTML/模块转换走独立 lane，RUNTIME_PREVIEW_VITE_TASK_* 生效。
          await runWithPreviewBudget(async () => {
          const queryToken = new URL(strippedUrl || '/', 'http://runtime.local').searchParams.get('token') || ''
          const headerToken = String(req.headers[previewHeaderName] || '')
          if (headerToken && queryToken && headerToken !== queryToken) {
            throw new PreviewGatewayError(403, 'PREVIEW_CONTEXT_CONFLICT', '预览票据来源冲突。')
          }
          const previewToken = headerToken || queryToken
          if (!previewToken) {
            throw new PreviewGatewayError(401, 'PREVIEW_CONTEXT_REQUIRED', '缺少预览上下文令牌。')
          }

          const verified = await verifyPreviewToken(previewToken, {
            jwksUrl: options.jwksUrl || process.env.RUNTIME_PREVIEW_JWKS_URL || '',
            audience: options.previewAudience || process.env.RUNTIME_PREVIEW_TOKEN_AUDIENCE || DEFAULT_PREVIEW_AUDIENCE,
            timeoutMs: jwksTimeoutMs,
          })
          previewArtifactId = verified.publicContext.artifactId
          rememberPreviewToken(previewTokenCache, verified.publicContext.artifactId, previewToken)
          // 服务令牌可从请求头种子缓存，也可在缺失时用 previewToken 向 Backend 换票恢复；
          // 任一副本不依赖其它副本的进程内缓存即可完成鉴权与回源。
          const headerServiceToken = String(req.headers[serviceTokenHeaderName] || '')
          const serviceToken = await ensureRuntimeServiceToken({
            artifactId: verified.publicContext.artifactId,
            previewToken,
            backendApiBaseUrl: options.backendApiBaseUrl || process.env.RUNTIME_BACKEND_API_BASE_URL || '',
            serviceTokenCache,
            requestTimeoutMs: backendRequestTimeoutMs,
            headerServiceToken: verified.memberBound ? undefined : headerServiceToken || undefined,
          })
          const resolvedAssetBase = resolvePreviewAssetBase(
            String(req.headers[previewAssetBaseHeaderName] || ''),
            assetBase,
          )

          const backendClient = createBackendClient({
            backendApiBaseUrl: options.backendApiBaseUrl || process.env.RUNTIME_BACKEND_API_BASE_URL || '',
            serviceToken,
            previewToken,
            requestTimeoutMs: backendRequestTimeoutMs,
          })

          const [manifest, configBundle, shellCssAsset] = await Promise.all([
            fetchArtifactManifest(verified.publicContext.artifactId, backendClient, manifestCache, caches),
            backendClient.fetchConfigBundle(verified.publicContext.artifactId),
            resolvePreviewShellCss(),
          ])

          assertManifestMatchesContext(manifest, verified.publicContext)
          kitGateCache.set(
            buildPreviewCacheKey(verified.publicContext.artifactId, `kit:${verified.publicContext.tenantId}`),
            createRuntimeKitGateFromModuleResolver(configBundle.module_resolver, runtimeRoot),
            { artifactId: verified.publicContext.artifactId },
          )
          const prebundleEligible = isPrebundleEligiblePreview(verified.publicContext)
          artifactPrebundleEligibilityCache.set(
            buildPreviewCacheKey(verified.publicContext.artifactId, PREVIEW_CACHE_IDENTITY_PREBUNDLE),
            prebundleEligible,
            { artifactId: verified.publicContext.artifactId },
          )
          const shellBundle = prebundleEligible ? resolvePreviewShellBundle() : null

          sendHtml(res, buildPreviewHtml({
            assetBase: resolvedAssetBase,
            publicContext: verified.publicContext,
            previewToken,
            previewTailwindPath,
            previewShellCssPath: shellCssAsset.hrefPath,
            previewShellBundle: shellBundle,
            configBundle: {
              ...configBundle,
              manifest,
            },
          }))
          const requestDurationMs = Date.now() - requestStartedAt
          recordRuntimeWorkload('preview', requestDurationMs)
          if (isRuntimeAccessLogEnabled()) {
            logRuntimeServer('info', 'runtime.preview.request.completed', 'Runtime 预览入口请求完成。', {
              module: 'runtime.preview',
              request_id: String(req.headers['x-request-id'] || ''),
              duration_ms: requestDurationMs,
              trace_id: verified.publicContext.traceId,
              artifact_id: verified.publicContext.artifactId,
              workspace_id: verified.publicContext.workspaceId,
              project_id: verified.publicContext.projectId,
              scope_type: verified.publicContext.scopeType,
              preview_kind: verified.publicContext.previewKind,
              status_code: 200,
            })
          }
          })
        } catch (error) {
          const previewError = error instanceof PreviewGatewayError ? error : null
          const schedulerError = error instanceof RuntimeViteTaskSchedulerError ? error : null
          recordRuntimeWorkload(
            'preview',
            Date.now() - requestStartedAt,
            previewError?.statusCode === 504 || schedulerError?.statusCode === 504
              ? 'timeout'
              : 'error',
          )
          logRuntimeServer('error', 'runtime.preview.request.failed', 'Runtime 预览入口请求失败。', {
            module: 'runtime.preview',
            request_id: String(req.headers['x-request-id'] || ''),
            error: toLoggableError(error),
          })
          sendPreviewError(res, error, {
            artifactId: previewArtifactId,
            workbenchUrl: String(req.headers['x-runtime-preview-workbench-url'] || ''),
          })
        }
      })
    },

    async resolveId(source, importer) {
      if (source.startsWith(DISALLOWED_REMOTE_IMPORT_PREFIX)) {
        return source
      }
      const parsedSource = parseRemoteModuleId(source)
      if (parsedSource) {
        // Vue SFC 子请求会丢弃 ctx；此处仅从 importer 的 ctx 回填，使样式/脚本
        // 子请求的模块 ID 自带预览上下文。绝不从进程内缓存取凭证——缓存票据
        // 可能属于其它请求者，不能替代本次请求的鉴权。
        if (parsedSource.previewToken) {
          return source
        }
        const recoveredPreviewToken = recoverPreviewToken(parsedSource.artifactId, importer)
        if (recoveredPreviewToken) {
          return attachRemoteModulePreviewToken(source, recoveredPreviewToken)
        }
        return source
      }

      const importerInfo = importer ? parseRemoteModuleId(importer) : null
      if (!importerInfo) {
        return null
      }
      if (isForbiddenSceneImport(source)) {
        throw new PreviewGatewayError(400, 'SCENE_GSAP_IMPORT_FORBIDDEN', SCENE_GSAP_IMPORT_MESSAGE)
      }

      // Vite alias 早于用户插件执行，必须同时识别展开后的绝对路径和原始/相对入口。
      const kitPath = normalizeRuntimeKitImportPath(source, runtimeRoot, importerInfo.modulePath)
      if (kitPath || normalizeRuntimeLocalModulePath(source, runtimeRoot, importerInfo.modulePath)) {
        const gate = await resolveArtifactKitGate(importerInfo.artifactId, importerInfo.previewToken || '')
        let allowedKitPath: string
        try {
          allowedKitPath = assertRuntimeKitImportAllowed(source, gate, importerInfo.modulePath)
        } catch (error) {
          if ((error as { code?: string } | null)?.code === 'RUNTIME_LOCAL_IMPORT_FORBIDDEN') {
            throw new PreviewGatewayError(
              403,
              'RUNTIME_LOCAL_IMPORT_FORBIDDEN',
              error instanceof Error ? error.message : '禁止导入未开放的 Runtime 本地模块。',
            )
          }
          throw error
        }
        if (kitPath) {
          const bundle = await resolveRemotePrebundleBundle(importerInfo.artifactId, importerInfo.previewToken || '')
          const mappedKitFile = bundle?.kitEntries?.[allowedKitPath]
          if (mappedKitFile) {
            return {
              id: `${PREVIEW_SHELL_BUNDLE_PREFIX}${mappedKitFile}`,
              external: true,
            }
          }
          return null
        }
      }

      if (source === 'vue' || source === 'vue-router' || source === '\0plugin-vue:export-helper') {
        const bundle = await resolveRemotePrebundleBundle(importerInfo.artifactId, importerInfo.previewToken || '')
        if (bundle) {
          const mappedFile = source === 'vue'
            ? bundle.sharedEntries.vue
            : source === 'vue-router'
              ? bundle.sharedEntries.vueRouter
              : bundle.sharedEntries.sfcRuntime
          return {
            id: `${PREVIEW_SHELL_BUNDLE_PREFIX}${mappedFile}`,
            external: true,
          }
        }
      }

      const resolveResult = resolveRemoteModuleImport(source, importerInfo.modulePath)
      if (resolveResult.type === 'ignore') {
        return null
      }
      if (resolveResult.type === 'disallowed') {
        return `${DISALLOWED_REMOTE_IMPORT_PREFIX}${encodeURIComponent(resolveResult.source)}`
      }
      const resolvedModulePath = resolveResult.modulePath
      if (!resolvedModulePath || isBuiltinLocalViewPath(resolvedModulePath) || isRuntimeLocalPublicModulePath(resolvedModulePath)) {
        return null
      }

      return buildRemoteModuleId(importerInfo.artifactId, resolvedModulePath, importerInfo.previewToken)
    },

    async load(id) {
      if (id.startsWith(DISALLOWED_REMOTE_IMPORT_PREFIX)) {
        const rawSource = decodeURIComponent(id.slice(DISALLOWED_REMOTE_IMPORT_PREFIX.length))
        throw new PreviewGatewayError(
          403,
          'RUNTIME_LOCAL_IMPORT_FORBIDDEN',
          `远程模块引用了未开放的 Runtime 本地模块：${rawSource}`,
        )
      }

      const parsed = parseRemoteModuleId(id)
      if (!parsed) {
        return null
      }
      // 子块由 Vue loader 从刚恢复的描述符读取，不能把完整 SFC 当作 CSS/script 返回。
      if (new URL(id, 'http://runtime.local').searchParams.has('vue')) return null
      const moduleLoadStartedAt = Date.now()
      try {
        // 只认模块 ID 自带的 previewToken（来自本次请求链），绝不从进程内缓存取凭证。
        // 缓存票据可能是其它请求者写入的，用它验签等于替他人鉴权。
        const { verified, backendClient } = await accessRemoteArtifact(parsed.artifactId, parsed.previewToken || '')

        const manifest = await fetchArtifactManifest(parsed.artifactId, backendClient, manifestCache, caches)
        assertManifestMatchesContext(manifest, verified.publicContext)

        const manifestEntry = manifest.modules[parsed.modulePath]
        if (!manifestEntry && !isPreviewEntryModuleRequest(parsed.modulePath, verified.publicContext.entryDescriptor)) {
          throw new PreviewGatewayError(404, 'MODULE_NOT_ALLOWED', `模块未包含在发布白名单中：${parsed.modulePath}`)
        }

        try {
          const moduleSource = await backendClient.fetchModuleSource(parsed.artifactId, parsed.modulePath)
          recordRuntimeWorkload('preview', Date.now() - moduleLoadStartedAt)
          return moduleSource
        } catch (error) {
          // 模块回源失败若是 artifact 失效，清理缓存避免旧条目继续声称可用
          if (isArtifactGoneError(error)) {
            invalidateArtifactCaches(caches, parsed.artifactId)
          }
          throw error
        }
      } catch (error) {
        recordRuntimeWorkload('preview', Date.now() - moduleLoadStartedAt)
        throw error
      }
    },
  }
}

/**
 * 预览网关错误类型，便于统一映射状态码与错误码。
 */
class PreviewGatewayError extends Error {
  statusCode: number
  code: string

  constructor(statusCode: number, code: string, message: string) {
    super(message)
    this.statusCode = statusCode
    this.code = code
  }
}

/**
 * 将 token 验签和 JWKS 拉取异常转换为预览网关错误。
 * @param error 原始异常
 * @returns 结构化预览错误
 */
function toPreviewTokenError(error: unknown): PreviewGatewayError {
  const name = error instanceof Error ? error.name : ''
  const message = error instanceof Error ? error.message : String(error || '')
  const lowerMessage = message.toLowerCase()
  if (name === 'JWKSTimeout' || lowerMessage.includes('timed out') || lowerMessage.includes('timeout')) {
    return new PreviewGatewayError(504, 'PREVIEW_JWKS_TIMEOUT', '预览 JWKS 获取超时。')
  }
  if (error instanceof TypeError && lowerMessage.includes('invalid url')) {
    return new PreviewGatewayError(503, 'JWKS_URL_INVALID', 'Runtime 预览 JWKS 地址无效。')
  }
  if (error instanceof TypeError || lowerMessage.includes('fetch failed')) {
    return new PreviewGatewayError(502, 'PREVIEW_JWKS_UNAVAILABLE', '预览 JWKS 获取失败。')
  }
  return new PreviewGatewayError(401, 'PREVIEW_CONTEXT_INVALID', '预览上下文令牌非法或已过期。')
}

/**
 * 解析当前 artifact 的 Runtime 服务令牌；缓存未命中时向 Backend 内部换票恢复。
 * 换票失败统一映射为预览网关错误，错误信息不携带令牌原文。
 * @param options 服务令牌恢复选项
 * @returns 可用于 Backend 内部接口的服务令牌
 */
async function ensureRuntimeServiceToken(options: {
  artifactId: string
  previewToken: string
  backendApiBaseUrl: string
  serviceTokenCache: ServiceTokenCache
  requestTimeoutMs: number
  headerServiceToken?: string
}): Promise<string> {
  try {
    const resolved = await resolveRuntimeServiceToken(options)
    return resolved.token
  } catch (error) {
    if (error instanceof PreviewServiceTokenError) {
      throw new PreviewGatewayError(error.statusCode, error.code, error.message)
    }
    throw error
  }
}

/**
 * 将异常转换为可安全写入日志的结构化字段：错误信息经 JWT 脱敏，避免令牌原文进入日志。
 * @param error 原始异常
 * @returns 可写入日志的错误摘要
 */
function toLoggableError(error: unknown): Record<string, unknown> {
  if (error instanceof PreviewGatewayError) {
    return {
      name: error.name,
      code: error.code,
      statusCode: error.statusCode,
      message: redactJwtForLog(error.message),
    }
  }
  if (error instanceof Error) {
    return {
      name: error.name,
      message: redactJwtForLog(error.message),
    }
  }
  return { message: redactJwtForLog(String(error || '')) }
}

/**
 * 恢复远程模块 ID 缺失的预览令牌：只认 importer 的 ctx。
 * 绝不从进程内 previewToken 缓存取凭证——缓存票据可能属于其它请求者。
 * @param artifactId 目标 artifact ID
 * @param importer 导入方模块 ID
 * @returns 可回填的预览令牌；无法恢复时返回空串
 */
function recoverPreviewToken(
  artifactId: string,
  importer: string | undefined,
): string {
  const importerInfo = importer ? parseRemoteModuleId(importer) : null
  if (importerInfo?.previewToken && importerInfo.artifactId === artifactId) {
    return importerInfo.previewToken
  }
  return ''
}

/**
 * 写入预览令牌缓存。仅作非鉴权加速线索，禁止用作请求鉴权凭证。
 * @param previewTokenCache 预览令牌缓存
 * @param artifactId artifact 标识
 * @param previewToken 预览令牌
 */
function rememberPreviewToken(
  previewTokenCache: PreviewBoundedCache<string>,
  artifactId: string,
  previewToken: string,
): void {
  previewTokenCache.set(
    buildPreviewCacheKey(artifactId, PREVIEW_CACHE_IDENTITY_PREVIEW_TOKEN),
    previewToken,
    { artifactId },
  )
}

/**
 * 在 artifact 失效（Backend 404 等）时清理对应缓存条目，避免旧缓存继续声称可用。
 * @param caches 预览侧进程内缓存集合
 * @param artifactId preview artifact ID
 */
function invalidateArtifactCaches(
  caches: PreviewCacheBundle,
  artifactId: string,
): void {
  caches.manifestCache.invalidateArtifact(artifactId)
  caches.previewTokenCache.invalidateArtifact(artifactId)
  caches.serviceTokenCache.invalidateArtifact(artifactId)
  caches.tailwindCssCache.invalidateArtifact(artifactId)
  caches.kitGateCache.invalidateArtifact(artifactId)
  caches.artifactPrebundleEligibilityCache.invalidateArtifact(artifactId)
}

/**
 * 预览侧进程内缓存集合；仅用于加速，副本丢失不影响正确性。
 */
interface PreviewCacheBundle {
  manifestCache: PreviewBoundedCache<RuntimePreviewArtifactManifest>
  previewTokenCache: PreviewBoundedCache<string>
  serviceTokenCache: ServiceTokenCache
  tailwindCssCache: PreviewBoundedCache<string>
  kitGateCache: PreviewBoundedCache<RuntimeKitImportGate>
  artifactPrebundleEligibilityCache: PreviewBoundedCache<boolean>
}

/**
 * 判断当前预览上下文是否符合生产预打包预览壳启用条件（覆盖 project/page/component/asset 全量 4 种预览模式，含 page_visual_edit_preview）。
 * @param publicContext 已验签的公开预览上下文
 * @returns 是否启用预打包生产预览壳
 */
function isPrebundleEligiblePreview(
  publicContext: RuntimePreviewContext,
): boolean {
  return PREBUNDLE_ELIGIBLE_PREVIEW_KINDS.has(publicContext.previewKind)
}

/**
 * 根据 `@/views`、`/src/views` 或相对路径计算远程视图导入目标。
 * @param source import 源
 * @param importerPath 导入方逻辑路径
 * @returns 目标逻辑路径；非远程视图导入时返回 null
 */
function resolveRemoteModuleImport(
  source: string,
  importerPath: string,
): { type: 'remote'; modulePath: string } | { type: 'ignore' } | { type: 'disallowed'; source: string } {
  const normalizedSource = String(source || '').trim().replace(/\\/g, '/')
  if (!normalizedSource) {
    return { type: 'ignore' }
  }

  if (normalizedSource.startsWith('@workspace-components/')) {
    return { type: 'remote', modulePath: normalizeRuntimeModulePath(normalizedSource) }
  }

  if (
    normalizedSource.startsWith('@/views/')
    || normalizedSource.startsWith('/src/views/')
    || normalizedSource.startsWith('src/views/')
    || normalizedSource.startsWith('views/')
  ) {
    return { type: 'remote', modulePath: normalizeRuntimeModulePath(normalizedSource) }
  }

  if (normalizedSource.startsWith('@/')) {
    const normalizedModulePath = normalizeRuntimeModulePath(normalizedSource)
    if (isBuiltinLocalViewPath(normalizedModulePath)) {
      return { type: 'ignore' }
    }
    return { type: 'disallowed', source: normalizedSource }
  }

  if (normalizedSource.startsWith('./') || normalizedSource.startsWith('../')) {
    const importerDir = posix.dirname(importerPath)
    const normalizedModulePath = normalizeRuntimeModulePath(posix.normalize(posix.join(importerDir, normalizedSource)))
    if (!normalizedModulePath) {
      return { type: 'ignore' }
    }
    if (isBuiltinLocalViewPath(normalizedModulePath)) {
      return { type: 'ignore' }
    }
    if (normalizedModulePath.startsWith('src/views/') || normalizedModulePath.startsWith('src/workspace-components/')) {
      return { type: 'remote', modulePath: normalizedModulePath }
    }
    return { type: 'ignore' }
  }

  return { type: 'ignore' }
}

export { createRuntimeKitGateFromModuleResolver }

/**
 * 规范化 Vite base，根路径返回空串。
 * @param rawBase 原始 base 配置
 * @returns 规范化前缀
 */
function normalizeBasePath(rawBase: string): string {
  const normalized = String(rawBase || '/').trim()
  if (!normalized || normalized === '/' || normalized === '.' || normalized === './') {
    return ''
  }

  const stripped = normalized
    .replace(/^\.\//, '')
    .replace(/^\/+|\/+$/g, '')

  return stripped ? `/${stripped}` : ''
}

/**
 * 提取 URL pathname。
 * @param rawUrl 原始 URL
 * @returns pathname
 */
function getPathname(rawUrl: string): string {
  return String(rawUrl || '').split('?')[0] || '/'
}

/**
 * 规范化正整数超时配置。
 * @param value 原始配置值
 * @param fallback 默认值
 * @returns 可用于请求的毫秒数
 */
function normalizePositiveInteger(value: unknown, fallback: number): number {
  const normalized = Number(value)
  if (!Number.isFinite(normalized) || normalized <= 0) {
    return fallback
  }
  return Math.round(normalized)
}

/**
 * 校验 PreviewContextToken，并构造可公开注入浏览器的上下文。
 * @param token JWS 令牌
 * @param options 校验选项
 * @returns 校验后的结果
 */
async function verifyPreviewToken(token: string, options: { jwksUrl: string; audience: string; timeoutMs?: number }): Promise<{
  memberBound: boolean
  publicContext: RuntimePreviewContext
}> {
  if (!options.jwksUrl) {
    throw new PreviewGatewayError(503, 'JWKS_URL_MISSING', 'Runtime 未配置预览 JWKS 地址。')
  }

  let payload: JWTPayload
  try {
    const jwks = createRemoteJWKSet(new URL(options.jwksUrl), {
      timeoutDuration: normalizePositiveInteger(options.timeoutMs, DEFAULT_JWKS_TIMEOUT_MS),
    })
    const verified = await jwtVerify(token, jwks, {
      audience: options.audience,
      // 预览票据固定 RS256；必须带 exp，拒绝无过期时间的永不过期令牌。
      algorithms: ['RS256'],
      clockTolerance: 5,
      requiredClaims: ['exp', 'jti'],
    })
    payload = verified.payload
  } catch (error) {
    throw toPreviewTokenError(error)
  }

  const claims = payload as PreviewTokenClaims
  assertRuntimeVersion(
    typeof claims.runtime_version_fingerprint === 'string' ? claims.runtime_version_fingerprint : undefined,
    formatRuntimeVersionFingerprint(),
  )
  if (
    !claims.jti
    || !claims.tenant_id
    || !claims.artifact_id
    || !claims.preview_kind
    || !claims.scope_type
    || !claims.workspace_id
    || !claims.entry_descriptor
    || !claims.asset_base_url
    || !claims.trace_id
  ) {
    throw new PreviewGatewayError(401, 'PREVIEW_CONTEXT_INVALID', '预览上下文缺少必填声明。')
  }

  const entryDescriptor = normalizeEntryDescriptor(claims.entry_descriptor)
  if (claims.scope_type === 'project' && !claims.project_id) {
    throw new PreviewGatewayError(401, 'PREVIEW_CONTEXT_INVALID', '项目级预览缺少 project_id。')
  }
  if (
    claims.scope_type === 'workspace_component'
    && (!claims.component_code || claims.component_version_no === undefined || claims.component_source === 'runtime_kit')
  ) {
    throw new PreviewGatewayError(401, 'PREVIEW_CONTEXT_INVALID', '工作空间组件预览上下文缺少组件版本声明。')
  }
  if (
    claims.scope_type === 'runtime_kit_component'
    && (
      claims.component_source !== 'runtime_kit'
      || !claims.runtime_kit_component_name
      || !claims.runtime_kit_manifest_version
    )
  ) {
    throw new PreviewGatewayError(401, 'PREVIEW_CONTEXT_INVALID', 'Runtime Kit 组件预览上下文缺少内建能力声明。')
  }
  if (claims.scope_type === 'workspace_asset' && !claims.asset_id) {
    throw new PreviewGatewayError(401, 'PREVIEW_CONTEXT_INVALID', '资源预览上下文缺少 asset_id。')
  }

  return {
    memberBound: (payload.workspace_grant as { kind?: string } | undefined)?.kind === "member",
    publicContext: {
      artifactId: String(claims.artifact_id),
      tenantId: String(claims.tenant_id),
      previewKind: claims.preview_kind,
      scopeType: claims.scope_type,
      workspaceId: String(claims.workspace_id),
      projectId: claims.project_id ? String(claims.project_id) : undefined,
      entryDescriptor,
      assetBaseUrl: String(claims.asset_base_url),
      assetBaseUrlAuth: resolvePreviewAssetBaseAuth(claims.asset_base_url_auth, String(claims.asset_base_url)),
      traceId: String(claims.trace_id),
      componentPreviewMode: claims.component_preview_mode,
      componentSource: claims.component_source,
      componentCode: claims.component_code ? String(claims.component_code) : undefined,
      componentVersionNo: claims.component_version_no !== undefined ? Number(claims.component_version_no) : undefined,
      runtimeKitComponentName: claims.runtime_kit_component_name ? String(claims.runtime_kit_component_name) : undefined,
      runtimeKitManifestVersion: claims.runtime_kit_manifest_version ? String(claims.runtime_kit_manifest_version) : undefined,
      assetId: claims.asset_id ? String(claims.asset_id) : undefined,
    },
  }
}

/**
 * 规范化入口描述，避免非法 token 结构直接进入运行时。
 * @param value token 中的入口描述
 * @returns 规范化后的入口描述
 */
function normalizeEntryDescriptor(value: unknown): RuntimePreviewEntryDescriptor {
  if (!value || typeof value !== 'object' || Array.isArray(value)) {
    throw new PreviewGatewayError(401, 'PREVIEW_CONTEXT_INVALID', '预览入口描述格式非法。')
  }

  const source = value as Record<string, unknown>
  const entryType = String(source.entry_type || '')
  if (entryType === 'route') {
    const route = String(source.route || '').trim()
    if (!route) {
      throw new PreviewGatewayError(401, 'PREVIEW_CONTEXT_INVALID', 'route 预览缺少 route。')
    }
    return { entry_type: 'route', route }
  }
  if (entryType === 'module') {
    const modulePath = normalizeRuntimeModulePath(String(source.module_path || ''))
    if (!modulePath) {
      throw new PreviewGatewayError(401, 'PREVIEW_CONTEXT_INVALID', 'module 预览缺少 module_path。')
    }
    return { entry_type: 'module', module_path: modulePath }
  }
  if (entryType === 'component_host') {
    return { entry_type: 'component_host' }
  }
  if (entryType === 'asset_host') {
    return { entry_type: 'asset_host' }
  }
  throw new PreviewGatewayError(401, 'PREVIEW_CONTEXT_INVALID', '未知的预览入口类型。')
}

/**
 * 构造 Backend 内部 API 客户端。
 * @param options 客户端参数
 * @returns 内部 API 客户端
 */function createBackendClient(options: {
  backendApiBaseUrl: string
  serviceToken: string
  previewToken?: string
  requestTimeoutMs?: number
}) {
  if (!options.backendApiBaseUrl) {
    throw new PreviewGatewayError(503, 'BACKEND_API_BASE_URL_MISSING', 'Runtime 未配置 Backend API 根地址。')
  }
  if (!options.serviceToken) {
    throw new PreviewGatewayError(503, 'RUNTIME_SERVICE_TOKEN_REQUIRED', 'Runtime 未获取到服务级令牌。')
  }

  const apiBaseUrl = options.backendApiBaseUrl.replace(/\/+$/, '')
  const requestTimeoutMs = normalizePositiveInteger(options.requestTimeoutMs, DEFAULT_BACKEND_REQUEST_TIMEOUT_MS)
  const defaultHeaders: Record<string, string> = {
    Authorization: `Bearer ${options.serviceToken}`,
  }
  if (options.previewToken) {
    defaultHeaders['x-runtime-preview-context'] = options.previewToken
  }

  return {
    async fetchManifest(artifactId: string): Promise<RuntimePreviewArtifactManifest> {
      return requestJson<RuntimePreviewArtifactManifest>(
        `${apiBaseUrl}/internal/runtime/preview-artifacts/${encodeURIComponent(artifactId)}/manifest`,
        defaultHeaders,
        requestTimeoutMs,
      )
    },

    async fetchConfigBundle(artifactId: string): Promise<RuntimePreloadedConfigBundle> {
      return requestJson<RuntimePreloadedConfigBundle>(
        `${apiBaseUrl}/internal/runtime/preview-artifacts/${encodeURIComponent(artifactId)}/config-bundle`,
        defaultHeaders,
        requestTimeoutMs,
      )
    },

    async fetchModuleSource(artifactId: string, modulePath: string): Promise<string> {
      const url = `${apiBaseUrl}/internal/runtime/preview-artifacts/${encodeURIComponent(artifactId)}/modules?path=${encodeURIComponent(modulePath)}`
      const response = await fetchWithTimeout(
        url,
        {
          headers: {
            ...defaultHeaders,
            Accept: 'text/plain, application/json;q=0.9',
          },
        },
        requestTimeoutMs,
        'BACKEND_MODULE_REQUEST_TIMEOUT',
      )
      if (!response.ok) {
        throw await toPreviewError(response, 'MODULE_FETCH_FAILED')
      }
      return response.text()
    },
  }
}

/**
 * 请求 JSON 接口并统一处理错误。
 * @param url 请求地址
 * @param headers 请求头
 * @returns 解析后的 JSON
 */
async function requestJson<T>(url: string, headers: Record<string, string>, timeoutMs: number): Promise<T> {
  const response = await fetchWithTimeout(
    url,
    {
      headers: {
        ...headers,
        Accept: 'application/json',
      },
    },
    timeoutMs,
    'BACKEND_REQUEST_TIMEOUT',
  )
  if (!response.ok) {
    throw await toPreviewError(response, 'BACKEND_REQUEST_FAILED')
  }
  return response.json() as Promise<T>
}

/**
 * 带超时地请求 Backend 内部接口。
 * @param url 请求 URL
 * @param init fetch 参数
 * @param timeoutMs 超时时间
 * @param timeoutCode 超时错误码
 * @returns 原始响应
 */
async function fetchWithTimeout(
  url: string,
  init: RequestInit,
  timeoutMs: number,
  timeoutCode: string,
): Promise<Response> {
  const controller = new AbortController()
  const timeoutHandle = setTimeout(() => controller.abort(), timeoutMs)
  try {
    return await fetch(url, {
      ...init,
      signal: controller.signal,
    })
  } catch (error) {
    if (isAbortError(error)) {
      throw new PreviewGatewayError(504, timeoutCode, 'Backend 内部接口请求超时。')
    }
    throw new PreviewGatewayError(
      502,
      'BACKEND_REQUEST_FAILED',
      error instanceof Error ? error.message : 'Backend 内部接口请求失败。',
    )
  } finally {
    clearTimeout(timeoutHandle)
  }
}

/**
 * 判断 fetch 异常是否由 AbortController 触发。
 * @param error 原始异常
 * @returns 是否为取消请求
 */
function isAbortError(error: unknown): boolean {
  return error instanceof Error && error.name === 'AbortError'
}

/**
 * 将 Backend 响应转换为预览网关错误。
 * @param response 原始响应
 * @param fallbackCode 兜底错误码
 * @returns 统一错误对象
 */
async function toPreviewError(response: Response, fallbackCode: string): Promise<PreviewGatewayError> {
  let message = response.statusText || 'Backend 请求失败。'
  let code = fallbackCode
  try {
    const payload = await response.json()
    code = String(payload?.code || code)
    message = String(payload?.message || payload?.detail || message)
  } catch {
    // 忽略 JSON 解析异常，保留默认错误信息
  }
  return new PreviewGatewayError(response.status, code, message)
}

/**
 * 校验 manifest 与预览上下文声明是否一致。
 * @param manifest preview artifact manifest
 * @param previewContext 已校验的公开上下文
 */
export function assertManifestMatchesContext(
  manifest: RuntimePreviewArtifactManifest,
  previewContext: RuntimePreviewContext,
): void {
  if (
    manifest.artifact_id !== previewContext.artifactId
    || manifest.tenant_id !== previewContext.tenantId
    || manifest.preview_kind !== previewContext.previewKind
    || manifest.owner_scope?.scope_type !== previewContext.scopeType
    || String(manifest.owner_scope?.workspace_id || '') !== previewContext.workspaceId
  ) {
    throw new PreviewGatewayError(403, 'MANIFEST_CONTEXT_MISMATCH', '预览清单与预览上下文不一致。')
  }

  if (previewContext.scopeType === 'project' && String(manifest.owner_scope?.project_id || '') !== String(previewContext.projectId || '')) {
    throw new PreviewGatewayError(403, 'MANIFEST_CONTEXT_MISMATCH', '项目级预览 project_id 不一致。')
  }

  if (
    previewContext.scopeType === 'workspace_component'
    && (
      String(manifest.owner_scope?.component_code || '') !== String(previewContext.componentCode || '')
      || String(manifest.owner_scope?.component_version_no ?? '') !== String(previewContext.componentVersionNo ?? '')
    )
  ) {
    throw new PreviewGatewayError(403, 'MANIFEST_CONTEXT_MISMATCH', '工作空间组件预览版本声明不一致。')
  }

  if (
    previewContext.scopeType === 'runtime_kit_component'
    && (
      String(manifest.owner_scope?.runtime_kit_component_name || '') !== String(previewContext.runtimeKitComponentName || '')
      || String(manifest.owner_scope?.runtime_kit_manifest_version || '') !== String(previewContext.runtimeKitManifestVersion || '')
    )
  ) {
    throw new PreviewGatewayError(403, 'MANIFEST_CONTEXT_MISMATCH', 'Runtime Kit 组件能力声明不一致。')
  }

  if (
    previewContext.scopeType === 'workspace_asset'
    && String(manifest.owner_scope?.asset_id || '') !== String(previewContext.assetId || '')
  ) {
    throw new PreviewGatewayError(403, 'MANIFEST_CONTEXT_MISMATCH', '资源预览 asset_id 不一致。')
  }

  if (!isEntryDescriptorEqual(manifest.entry_descriptor, previewContext.entryDescriptor)) {
    throw new PreviewGatewayError(403, 'MANIFEST_CONTEXT_MISMATCH', '预览入口描述与 artifact 清单不一致。')
  }
}

/**
 * 比较两个入口描述是否语义一致。
 * @param left 左侧入口描述
 * @param right 右侧入口描述
 * @returns 是否一致
 */
function isEntryDescriptorEqual(left: RuntimePreviewEntryDescriptor, right: RuntimePreviewEntryDescriptor): boolean {
  return (
    left.entry_type === right.entry_type
    && String(left.route || '') === String(right.route || '')
    && String(left.module_path || '') === String(right.module_path || '')
  )
}

/**
 * 按 artifact 读取清单，允许缓存不可变 manifest 以减少重复请求。
 * 缓存键使用稳定内容身份；artifact 失效（Backend 404）时清理缓存并上抛错误。
 * @param artifactId preview artifact ID
 * @param backendClient Backend 客户端
 * @param manifestCache manifest 缓存
 * @param caches 预览缓存集合（用于 artifact 失效清理）
 * @returns 预览清单
 */
async function fetchArtifactManifest(
  artifactId: string,
  backendClient: ReturnType<typeof createBackendClient>,
  manifestCache: PreviewBoundedCache<RuntimePreviewArtifactManifest>,
  caches?: PreviewCacheBundle,
): Promise<RuntimePreviewArtifactManifest> {
  const cacheKey = buildPreviewCacheKey(artifactId, PREVIEW_CACHE_IDENTITY_MANIFEST)
  const cachedManifest = manifestCache.get(cacheKey)
  if (cachedManifest) {
    return cachedManifest
  }

  try {
    const manifest = await backendClient.fetchManifest(artifactId)
    manifestCache.set(cacheKey, manifest, { artifactId })
    return manifest
  } catch (error) {
    // artifact 失效（404 等）时不得继续声称可用，必须清理对应缓存条目
    if (isArtifactGoneError(error) && caches) {
      invalidateArtifactCaches(caches, artifactId)
    }
    throw error
  }
}

/**
 * 判断错误是否表示 artifact 已失效（Backend 404/失效），需要清理缓存。
 * @param error 预览网关错误
 * @returns 是否为 artifact 失效错误
 */
function isArtifactGoneError(error: unknown): boolean {
  if (!(error instanceof PreviewGatewayError)) {
    return false
  }
  if (error.statusCode === 404) {
    return true
  }
  return error.code === 'ARTIFACT_NOT_FOUND' || error.code === 'PREVIEW_ARTIFACT_INVALID'
}

interface SnapdomResourceProxyRequestOptions {
  strippedUrl: string
  jwksUrl: string
  previewAudience: string
  backendApiBaseUrl: string
  jwksTimeoutMs: number
  backendRequestTimeoutMs: number
  manifestCache: PreviewBoundedCache<RuntimePreviewArtifactManifest>
  previewTokenCache: PreviewBoundedCache<string>
  serviceTokenCache: ServiceTokenCache
  caches?: PreviewCacheBundle
}

interface RuntimeNodeRequest {
  method?: string
}

interface RuntimeNodeResponse {
  statusCode: number
  setHeader: (name: string, value: string) => void
  end: (chunk?: string | Buffer) => void
}

/**
 * 处理 snapDOM 截图阶段的远端资源代理请求。
 * @param req Node 请求对象
 * @param res Node 响应对象
 * @param options 请求上下文
 */
async function handleSnapdomResourceProxyRequest(
  req: RuntimeNodeRequest,
  res: RuntimeNodeResponse,
  options: SnapdomResourceProxyRequestOptions,
): Promise<void> {
  try {
    if (req.method && req.method !== 'GET' && req.method !== 'HEAD') {
      throw new PreviewGatewayError(405, 'METHOD_NOT_ALLOWED', '截图资源代理仅支持 GET。')
    }

    const requestUrl = new URL(options.strippedUrl || '/', 'http://runtime.local')
    const artifactId = String(requestUrl.searchParams.get('artifactId') || '')
    const previewToken = String(requestUrl.searchParams.get('token') || '')
    const sourceUrl = String(requestUrl.searchParams.get('url') || '')
    if (!artifactId || !previewToken || !sourceUrl) {
      throw new PreviewGatewayError(400, 'SNAPDOM_PROXY_QUERY_INVALID', '缺少 artifactId、token 或 url。')
    }
    if (!isHttpUrl(sourceUrl)) {
      throw new PreviewGatewayError(400, 'SNAPDOM_PROXY_URL_INVALID', '截图资源代理只允许 http/https 资源。')
    }

    const verified = await verifyPreviewToken(previewToken, {
      jwksUrl: options.jwksUrl,
      audience: options.previewAudience,
      timeoutMs: options.jwksTimeoutMs,
    })
    if (verified.publicContext.artifactId !== artifactId) {
      throw new PreviewGatewayError(403, 'ARTIFACT_MISMATCH', '预览 artifact 与截图资源代理请求不一致。')
    }
    rememberPreviewToken(options.previewTokenCache, artifactId, previewToken)

    // 服务令牌缓存仅加速：未命中时凭 previewToken 换票恢复，CSS/截图代理跨副本可用。
    const serviceToken = await ensureRuntimeServiceToken({
      artifactId,
      previewToken,
      backendApiBaseUrl: options.backendApiBaseUrl,
      serviceTokenCache: options.serviceTokenCache,
      requestTimeoutMs: options.backendRequestTimeoutMs,
    })

    const backendClient = createBackendClient({
      backendApiBaseUrl: options.backendApiBaseUrl,
      serviceToken,
      previewToken,
      requestTimeoutMs: options.backendRequestTimeoutMs,
    })
    const manifest = await fetchArtifactManifest(artifactId, backendClient, options.manifestCache, options.caches)
    assertManifestMatchesContext(manifest, verified.publicContext)

    if (!isAllowedSnapdomProxyResourceUrl(sourceUrl, manifest, verified.publicContext)) {
      throw new PreviewGatewayError(403, 'SNAPDOM_PROXY_RESOURCE_FORBIDDEN', '截图资源代理只允许访问当前 artifact 声明的静态资源。')
    }

    const response = await fetchWithTimeout(
      resolveSnapdomProxySourceUrl(sourceUrl, manifest, verified.publicContext, options.backendApiBaseUrl),
      {
        headers: buildSnapdomProxyFetchHeaders(sourceUrl, serviceToken, previewToken, manifest, verified.publicContext),
        redirect: 'error',
      },
      options.backendRequestTimeoutMs,
      'SNAPDOM_PROXY_REQUEST_TIMEOUT',
    )
    if (!response.ok) {
      throw await toPreviewError(response, 'SNAPDOM_PROXY_FETCH_FAILED')
    }

    const body = Buffer.from(await response.arrayBuffer())
    sendBinary(res, body, {
      contentType: response.headers.get('content-type') || inferContentTypeFromUrl(sourceUrl),
      isHead: req.method === 'HEAD',
    })
  } catch (error) {
    logRuntimeServer('error', 'runtime.preview.snapdom.failed', '截图资源代理请求失败。', {
      module: 'runtime.preview',
      error: toLoggableError(error),
    })
    sendSnapdomResourceProxyError(res, error)
  }
}

/**
 * 写入可供 snapDOM 读取的代理响应。
 * @param res Node 响应对象
 * @param body 二进制内容
 * @param options 响应选项
 */
function sendBinary(
  res: RuntimeNodeResponse,
  body: Buffer,
  options: { contentType: string; isHead: boolean },
): void {
  res.statusCode = 200
  res.setHeader('Content-Type', options.contentType || 'application/octet-stream')
  res.setHeader('Cache-Control', 'no-store')
  res.setHeader('Access-Control-Allow-Origin', '*')
  res.setHeader('Content-Length', String(body.length))
  res.end(options.isHead ? undefined : body)
}

/**
 * 输出 snapDOM 资源代理错误。
 * @param res Node 响应对象
 * @param error 错误对象
 */
function sendSnapdomResourceProxyError(res: RuntimeNodeResponse, error: unknown): void {
  const previewError = error instanceof PreviewGatewayError
    ? error
    : new PreviewGatewayError(500, 'SNAPDOM_PROXY_ERROR', error instanceof Error ? error.message : '截图资源代理异常。')

  res.statusCode = previewError.statusCode
  res.setHeader('Content-Type', 'text/plain; charset=utf-8')
  res.setHeader('Cache-Control', 'no-store')
  res.end(`${previewError.code}: ${previewError.message}`)
}

interface PreviewTailwindCssRequestOptions {
  strippedUrl: string
  jwksUrl: string
  previewAudience: string
  backendApiBaseUrl: string
  jwksTimeoutMs: number
  backendRequestTimeoutMs: number
  manifestCache: PreviewBoundedCache<RuntimePreviewArtifactManifest>
  previewTokenCache: PreviewBoundedCache<string>
  serviceTokenCache: ServiceTokenCache
  tailwindCssCache: PreviewBoundedCache<string>
  caches?: PreviewCacheBundle
}

/**
 * 处理预览 artifact 的 Tailwind utilities CSS 请求。
 * @param req Node 请求对象
 * @param res Node 响应对象
 * @param options 请求上下文
 */
async function handlePreviewTailwindCssRequest(
  req: RuntimeNodeRequest,
  res: RuntimeNodeResponse,
  options: PreviewTailwindCssRequestOptions,
): Promise<void> {
  try {
    if (req.method && req.method !== 'GET' && req.method !== 'HEAD') {
      throw new PreviewGatewayError(405, 'METHOD_NOT_ALLOWED', '预览 Tailwind CSS 入口仅支持 GET。')
    }

    const requestUrl = new URL(options.strippedUrl || '/', 'http://runtime.local')
    const artifactId = String(requestUrl.searchParams.get('artifactId') || '')
    const previewToken = String(requestUrl.searchParams.get('token') || '')
    if (!artifactId || !previewToken) {
      throw new PreviewGatewayError(400, 'PREVIEW_TAILWIND_QUERY_INVALID', '缺少 artifactId 或 token。')
    }

    const verified = await verifyPreviewToken(previewToken, {
      jwksUrl: options.jwksUrl,
      audience: options.previewAudience,
      timeoutMs: options.jwksTimeoutMs,
    })
    if (verified.publicContext.artifactId !== artifactId) {
      throw new PreviewGatewayError(403, 'ARTIFACT_MISMATCH', '预览 artifact 与 Tailwind CSS 请求不一致。')
    }
    rememberPreviewToken(options.previewTokenCache, artifactId, previewToken)

    // 服务令牌缓存仅加速：未命中时凭 previewToken 换票恢复，CSS/截图代理跨副本可用。
    const serviceToken = await ensureRuntimeServiceToken({
      artifactId,
      previewToken,
      backendApiBaseUrl: options.backendApiBaseUrl,
      serviceTokenCache: options.serviceTokenCache,
      requestTimeoutMs: options.backendRequestTimeoutMs,
    })

    const backendClient = createBackendClient({
      backendApiBaseUrl: options.backendApiBaseUrl,
      serviceToken,
      previewToken,
      requestTimeoutMs: options.backendRequestTimeoutMs,
    })
    const manifest = await fetchArtifactManifest(artifactId, backendClient, options.manifestCache, options.caches)
    assertManifestMatchesContext(manifest, verified.publicContext)

    const sources = await collectPreviewTailwindSources({
      artifactId,
      manifest,
      entryDescriptor: verified.publicContext.entryDescriptor,
      backendClient,
    })
    // 缓存键使用稳定内容身份（artifact + 源码签名），换票不产生新的缓存身份
    const cacheKey = buildPreviewCacheKey(artifactId, buildPreviewTailwindCacheSignature(sources))
    const cachedCss = options.tailwindCssCache.get(cacheKey)
    if (cachedCss !== undefined) {
      return sendCss(res, cachedCss)
    }

    let css: string
    try {
      css = await compilePreviewTailwindUtilities(sources)
    } catch (error) {
      logRuntimeServer('error', 'runtime.preview.tailwind.compile.failed', '预览 Tailwind CSS 编译失败。', {
        module: 'runtime.preview',
        artifact_id: artifactId,
        moduleCount: sources.length,
        error: toLoggableError(error),
      })
      css = `/* preview tailwind compile failed: ${escapeCssComment(error instanceof Error ? error.message : String(error))} */\n`
    }

    options.tailwindCssCache.set(cacheKey, css, { artifactId })
    sendCss(res, css)
  } catch (error) {
    logRuntimeServer('error', 'runtime.preview.tailwind.request.failed', '预览 Tailwind CSS 请求失败。', {
      module: 'runtime.preview',
      error: toLoggableError(error),
    })
    sendPreviewTailwindErrorCss(res, error)
  }
}

/**
 * 生成预览页 HTML，并注入公开上下文、预加载配置与 PreviewContextToken。
 * @param params HTML 参数
 * @returns HTML 文本
 */
export function buildPreviewHtml(params: {
  assetBase: string
  publicContext: RuntimePreviewContext
  previewToken: string
  previewTailwindPath?: string
  previewShellCssPath?: string
  previewShellBundle?: Pick<PreviewShellBundle, 'entryFile' | 'entryPreloadFiles' | 'entryCssFiles'> | null
  configBundle: RuntimePreloadedConfigBundle
}): string {
  const versionBase = withRuntimeVersionBase(params.assetBase)
  const viteClientPath = `${versionBase}/@vite/client`
  const mainEntryPath = `${versionBase}/src/main.ts`
  const previewShellCssTag = params.previewShellCssPath
    ? `\n    <link rel="stylesheet" data-runtime-shell-css href="${buildPreviewShellStylesheetHref(versionBase, params.previewShellCssPath)}" />`
    : ''
  const previewTailwindHref = buildPreviewTailwindStylesheetHref({
    assetBase: versionBase,
    artifactId: params.publicContext.artifactId,
    previewToken: params.previewToken,
    previewTailwindPath: params.previewTailwindPath,
  })
  const serializedContext = serializeForInlineScript(params.publicContext)
  const serializedToken = serializeForInlineScript(params.previewToken)
  const serializedConfig = serializeForInlineScript(params.configBundle)
  const serializedRuntimePublicBaseUrl = serializeForInlineScript(versionBase)
  const shellBundle = params.previewShellBundle || null

  const runtimeScriptsAndStyles = shellBundle
    ? (() => {
        const bundleCssTags = shellBundle.entryCssFiles
          .map(file => `\n    <link rel="stylesheet" data-runtime-shell-bundle-css href="${versionBase}${PREVIEW_SHELL_BUNDLE_PREFIX}${file}" />`)
          .join('')
        const preloadTags = shellBundle.entryPreloadFiles
          .map(file => `\n    <link rel="modulepreload" href="${versionBase}${PREVIEW_SHELL_BUNDLE_PREFIX}${file}" />`)
          .join('')
        const bundleEntryHref = `${versionBase}${PREVIEW_SHELL_BUNDLE_PREFIX}${shellBundle.entryFile}`
        return `${previewShellCssTag}${bundleCssTags}
    <link rel="stylesheet" href="${previewTailwindHref}" />${preloadTags}
    <script type="module" src="${bundleEntryHref}"></script>`
      })()
    : `
    <script type="module" src="${viteClientPath}"></script>${previewShellCssTag}
    <link rel="stylesheet" href="${previewTailwindHref}" />
    <script type="module" src="${mainEntryPath}"></script>`

  return `<!doctype html>
<html lang="zh-CN">
  <head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1.0" />
    <title>Runtime Preview</title>
    <style>
      html, body, #app { margin: 0; width: 100%; height: 100%; background: #f8fafc; }
      body { overflow: hidden; font-family: 'Web Presentation Sans', "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif; }
    </style>
    <script>
      window.__RUNTIME_PREVIEW_CONTEXT__ = ${serializedContext};
      window.__RUNTIME_PREVIEW_TOKEN__ = ${serializedToken};
      window.__RUNTIME_PRELOADED_CONFIG__ = ${serializedConfig};
      window.__RUNTIME_PUBLIC_BASE_URL__ = ${serializedRuntimePublicBaseUrl};
    </script>${runtimeScriptsAndStyles}
  </head>
  <body>
    <div id="app"></div>
  </body>
</html>`
}

/**
 * 解析当前预览 HTML 应使用的前端资源根地址。
 * @param requestAssetBase Backend 透传的浏览器可访问 Runtime 地址
 * @param fallbackAssetBase Runtime 当前服务推导出的兜底地址
 * @returns 最终资源根地址
 */
export function resolvePreviewAssetBase(requestAssetBase: string, fallbackAssetBase: string): string {
  const normalizedRequestAssetBase = normalizePreviewAssetBase(requestAssetBase)
  if (normalizedRequestAssetBase) {
    return normalizedRequestAssetBase
  }
  return normalizePreviewAssetBase(fallbackAssetBase)
}

/**
 * 将 JSON 安全序列化为可直接写入内联 script 的文本。
 * @param value 任意可 JSON 序列化值
 * @returns 已转义的 JSON 文本
 */
export function serializeForInlineScript(value: unknown): string {
  return JSON.stringify(value)
    .replace(/</g, '\\u003C')
    .replace(/>/g, '\\u003E')
    .replace(/&/g, '\\u0026')
    .replace(/\u2028/g, '\\u2028')
    .replace(/\u2029/g, '\\u2029')
}

/**
 * 规范化预览前端资源根地址，移除尾部斜杠。
 * @param rawValue 原始地址
 * @returns 规范化后的地址
 */
function normalizePreviewAssetBase(rawValue: string): string {
  return String(rawValue || '').trim().replace(/\/+$/, '')
}

/**
 * 输出 HTML 响应。
 * @param res Node 响应对象
 * @param html HTML 内容
 */
function sendHtml(res: RuntimeNodeResponse, html: string): void {
  res.statusCode = 200
  res.setHeader('Content-Type', 'text/html; charset=utf-8')
  // 预览 HTML 内嵌 bearer 票据与 ?token= 样式表链接，禁止中间层缓存与外泄 referrer。
  res.setHeader('Cache-Control', 'no-store')
  res.setHeader('Referrer-Policy', 'no-referrer')
  res.setHeader('X-Runtime-Version-Fingerprint', formatRuntimeVersionFingerprint())
  res.end(html)
}

/**
 * 输出 CSS 响应。
 * @param res Node 响应对象
 * @param css CSS 内容
 */
function sendCss(res: RuntimeNodeResponse, css: string): void {
  res.statusCode = 200
  res.setHeader('Content-Type', 'text/css; charset=utf-8')
  res.setHeader('Cache-Control', 'no-store')
  res.setHeader('X-Runtime-Version-Fingerprint', formatRuntimeVersionFingerprint())
  res.end(css)
}

/**
 * 输出预览 Tailwind CSS 错误响应，避免样式编译问题阻断页面脚本执行。
 * @param res Node 响应对象
 * @param error 错误对象
 */
function sendPreviewTailwindErrorCss(res: RuntimeNodeResponse, error: unknown): void {
  const previewError = error instanceof PreviewGatewayError
    ? error
    : new PreviewGatewayError(500, 'PREVIEW_TAILWIND_ERROR', error instanceof Error ? error.message : '预览 Tailwind CSS 生成失败。')

  res.statusCode = previewError.statusCode
  res.setHeader('Content-Type', 'text/css; charset=utf-8')
  res.setHeader('Cache-Control', 'no-store')
  res.end(`/* ${escapeCssComment(previewError.code)}: ${escapeCssComment(previewError.message)} */\n`)
}

/**
 * 输出统一预览错误响应。
 * @param res Node 响应对象
 * @param error 错误对象
 */
export function sendPreviewError(
  res: RuntimeNodeResponse, error: unknown, context: { artifactId?: string; workbenchUrl?: string } = {},
): void {
  // 指纹门禁等业务错误带 statusCode/code；不得被统一收成 500，
  // 否则 M05/组合 F 无法用 409 识别版本失配（PREVIEW_VERSION_SKEW）。
  const rawStatus = (error as { statusCode?: number } | null | undefined)?.statusCode
  const rawCode = (error as { code?: string } | null | undefined)?.code
  const message = error instanceof Error ? error.message : '预览网关异常。'
  const previewError = error instanceof PreviewGatewayError
    ? error
    : error instanceof RuntimeViteTaskSchedulerError
      ? new PreviewGatewayError(error.statusCode, error.code, error.message)
      : new PreviewGatewayError(
        typeof rawStatus === 'number' && rawStatus >= 400 && rawStatus <= 599 ? rawStatus : 500,
        rawCode || 'PREVIEW_GATEWAY_ERROR',
        message,
      )

  res.statusCode = previewError.statusCode
  res.setHeader('Content-Type', 'text/html; charset=utf-8')
  res.setHeader('Cache-Control', 'no-store')
  res.setHeader('Referrer-Policy', 'no-referrer')
  res.end(buildPreviewErrorDocument({ ...context, ...previewError, message: previewError.message }))
}

/**
 * 转义 CSS 注释内容，避免错误信息破坏 stylesheet。
 * @param value 原始文本
 * @returns 可安全写入 CSS 注释的文本
 */
function escapeCssComment(value: string): string {
  return String(value)
    .replace(/\*\//g, '* /')
    .replace(/[\r\n]+/g, ' ')
}
