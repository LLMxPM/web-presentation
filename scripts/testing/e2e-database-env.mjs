/**
 * 文件功能：集中生成平台 E2E 测试数据库环境变量，避免本地测试误用开发库。
 */
import { buildE2eRenderEnv } from './e2e-render-env.mjs'
import { buildE2eBuildWorkerEnv } from './e2e-runtime-env.mjs'
import { resolveServiceUrls } from './service-env.mjs'

export const E2E_DATABASE_MARKER = '_e2e'
export const DEFAULT_E2E_DATABASE_URL =
  'postgresql+asyncpg://postgres:postgres@127.0.0.1:5432/web_presentation_e2e'
export const DEFAULT_E2E_REDIS_URL = 'redis://127.0.0.1:6379/15'
export const DEFAULT_E2E_REDIS_KEY_PREFIX = 'web_presentation_e2e'
// E2E 固定合法 Fernet 密钥：与开发/生产密钥隔离，且不得是启动拒绝的占位值。
export const DEFAULT_E2E_AI_SECRET_ENCRYPTION_KEY = 'QGrysUq748SBU6jgw_kitFc9lEWAQWm2XhNVK4h6j1c='
export const DEFAULT_E2E_ADMIN_PASSWORD = 'StrongTestAdminPass#2026!'

export function buildE2eBackendEnv(extraEnv = {}) {
  const databaseUrl = resolveE2eDatabaseUrl()
  const urls = resolveServiceUrls()
  return {
    ...process.env,
    ...extraEnv,
    ...buildE2eRenderEnv(),
    ...buildE2eBuildWorkerEnv(),
    BACKEND_PUBLIC_BASE_URL: urls.backend,
    PAGE_SCREENSHOT_BACKEND_BASE_URL: urls.backend,
    RUNTIME_BASE_URL: urls.runtime,
    RUNTIME_PUBLIC_BASE_URL: urls.runtime,
    DATABASE_URL: databaseUrl,
    AI_DB_URL: process.env.E2E_AI_DB_URL || '',
    REDIS_URL: process.env.E2E_REDIS_URL || DEFAULT_E2E_REDIS_URL,
    REDIS_KEY_PREFIX: process.env.E2E_REDIS_KEY_PREFIX || DEFAULT_E2E_REDIS_KEY_PREFIX,
    AI_SECRET_ENCRYPTION_KEY:
      process.env.E2E_AI_SECRET_ENCRYPTION_KEY || DEFAULT_E2E_AI_SECRET_ENCRYPTION_KEY,
    DEFAULT_ADMIN_PASSWORD:
      process.env.E2E_DEFAULT_ADMIN_PASSWORD || DEFAULT_E2E_ADMIN_PASSWORD,
  }
}

/** 解析隔离测试库；可传入显式环境，规则与真实 E2E 入口保持一致。 */
export function resolveE2eDatabaseUrl(env = process.env) {
  const explicitDatabaseUrl = normalizeEnvValue(env.E2E_DATABASE_URL)
  if (explicitDatabaseUrl) {
    return requireE2eDatabaseUrl(explicitDatabaseUrl, 'E2E_DATABASE_URL')
  }

  const inheritedDatabaseUrl = normalizeEnvValue(env.DATABASE_URL)
  if (inheritedDatabaseUrl && databaseNameContainsE2eMarker(inheritedDatabaseUrl)) {
    return inheritedDatabaseUrl
  }

  return DEFAULT_E2E_DATABASE_URL
}

function requireE2eDatabaseUrl(databaseUrl, sourceName) {
  if (!databaseNameContainsE2eMarker(databaseUrl)) {
    throw new Error(`${sourceName} 指向的数据库名必须包含 ${E2E_DATABASE_MARKER}。`)
  }
  return databaseUrl
}

function databaseNameContainsE2eMarker(databaseUrl) {
  return extractDatabaseName(databaseUrl).includes(E2E_DATABASE_MARKER)
}

function extractDatabaseName(databaseUrl) {
  try {
    const parsedUrl = new URL(databaseUrl)
    const pathParts = parsedUrl.pathname.split('/').filter(Boolean)
    return decodeURIComponent(pathParts.at(-1) || '')
  } catch {
    const match = databaseUrl.match(/\/([^/?#]+)(?:[?#]|$)/)
    return match ? decodeURIComponent(match[1]) : ''
  }
}

function normalizeEnvValue(value) {
  return String(value || '').trim()
}
