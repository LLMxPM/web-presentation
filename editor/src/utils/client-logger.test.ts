/**
 * 文件功能：验证 Editor 浏览器端 logger 的脱敏、上报和去重行为。
 */
import { describe, expect, it, vi, afterEach } from 'vitest'

import { buildClientErrorPayload, logClientWarning, reportClientError } from './client-logger'

describe('client-logger', () => {
  afterEach(() => {
    vi.restoreAllMocks()
    vi.unstubAllGlobals()
    ;(import.meta.env as Record<string, unknown>).VITE_CLIENT_ERROR_REPORTING = undefined
  })

  it('should redact sensitive data from payload', () => {
    const payload = buildClientErrorPayload(
      new Error('failed?token=secret-token'),
      {
        route: '/demo?ctx=secret',
        context: {
          api_key: 'hidden',
          page_content: '<template>source</template>',
          safe: 'ok',
        },
      },
    )

    const serialized = JSON.stringify(payload)
    expect(serialized).not.toContain('secret-token')
    expect(serialized).not.toContain('hidden')
    expect(serialized).not.toContain('<template>source</template>')
    expect(payload.context?.safe).toBe('ok')
  })

  it('should report enabled errors once within dedupe window', async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response(null, { status: 202 }))
    vi.stubGlobal('fetch', fetchMock)
    vi.spyOn(console, 'error').mockImplementation(() => {})
    ;(import.meta.env as Record<string, unknown>).VITE_CLIENT_ERROR_REPORTING = 'true'

    const error = new Error('dedupe-error')
    reportClientError(error, { component: 'test' })
    reportClientError(error, { component: 'test' })
    await Promise.resolve()
    await Promise.resolve()

    expect(fetchMock).toHaveBeenCalledTimes(1)
    expect(fetchMock).toHaveBeenCalledWith(
      '/api/client-logs/errors',
      expect.objectContaining({
        method: 'POST',
        credentials: 'include',
      }),
    )
  })

  it('should summarize AxiosError without dumping bulky config or headers to console', () => {
    const warnSpy = vi.spyOn(console, 'warn').mockImplementation(() => {})
    const axiosLikeError = {
      isAxiosError: true,
      name: 'AxiosError',
      message: 'Request failed with status code 502',
      code: 'ERR_BAD_RESPONSE',
      response: { status: 502, data: { detail: 'bad gateway' } },
      config: {
        method: 'get',
        url: '/api/demo?token=secret-query-value',
        transitional: { silentJSONParsing: true },
        headers: { Authorization: 'Bearer secret-bearer-token-123456' },
      },
    }

    logClientWarning('读取业务时区失败，使用前端默认时区。', axiosLikeError)

    expect(warnSpy).toHaveBeenCalledTimes(1)
    const summary = warnSpy.mock.calls[0][1] as Record<string, unknown>
    const serialized = JSON.stringify(summary)
    expect(summary).toEqual({
      name: 'AxiosError',
      message: 'Request failed with status code 502',
      code: 'ERR_BAD_RESPONSE',
      status: 502,
      method: 'GET',
      url: '/api/demo?token=[redacted]',
    })
    expect(serialized).not.toContain('transitional')
    expect(serialized).not.toContain('secret-bearer-token-123456')
    expect(serialized).not.toContain('secret-query-value')
  })
})
