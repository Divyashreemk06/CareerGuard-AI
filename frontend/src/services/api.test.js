import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('./supabase', () => ({
  supabase: {
    auth: {
      getSession: vi.fn(async () => ({
        data: { session: { access_token: 'test-jwt-token' } },
      })),
    },
  },
}))

import { ApiError, apiRequest } from './api'

describe('apiRequest cancellation and response parsing', () => {
  const originalFetch = globalThis.fetch

  beforeEach(() => {
    vi.restoreAllMocks()
  })

  afterEach(() => {
    globalThis.fetch = originalFetch
  })

  it('rethrows AbortError unchanged when aborted during response.json()', async () => {
    const controller = new AbortController()
    const abortError = new DOMException('The operation was aborted.', 'AbortError')

    globalThis.fetch = vi.fn(async () => ({
      ok: true,
      status: 200,
      json: async () => {
        controller.abort()
        throw abortError
      },
    }))

    await expect(
      apiRequest('/chatbot/suggestions', { signal: controller.signal }),
    ).rejects.toBe(abortError)
  })

  it('rethrows AbortError unchanged when fetch() rejects with AbortError', async () => {
    const controller = new AbortController()
    const abortError = new DOMException('Aborted', 'AbortError')

    globalThis.fetch = vi.fn(async () => {
      throw abortError
    })

    await expect(
      apiRequest('/chatbot/suggestions', { signal: controller.signal }),
    ).rejects.toBe(abortError)
  })

  it('retains existing non-JSON fallback behavior for ordinary SyntaxError', async () => {
    globalThis.fetch = vi.fn(async () => ({
      ok: true,
      status: 200,
      json: async () => {
        throw new SyntaxError('Unexpected token < in JSON')
      },
    }))

    await expect(apiRequest('/chatbot/suggestions')).resolves.toBeNull()

    globalThis.fetch = vi.fn(async () => ({
      ok: false,
      status: 502,
      json: async () => {
        throw new SyntaxError('Bad Gateway HTML')
      },
    }))

    await expect(apiRequest('/chatbot/suggestions')).rejects.toMatchObject({
      name: 'ApiError',
      status: 502,
      code: 'INTERNAL_ERROR',
      message: 'Something went wrong.',
    })
  })

  it('attaches Bearer token and preserves structured ApiError envelopes', async () => {
    globalThis.fetch = vi.fn(async () => ({
      ok: false,
      status: 429,
      json: async () => ({
        error: {
          code: 'RATE_LIMITED',
          message: 'Chatbot rate limit reached.',
        },
      }),
    }))

    await expect(
      apiRequest('/chatbot/query', { method: 'POST', body: { message: 'hello' } }),
    ).rejects.toBeInstanceOf(ApiError)

    const [, init] = globalThis.fetch.mock.calls[0]
    expect(init.headers.Authorization).toBe('Bearer test-jwt-token')
    expect(init.headers['Content-Type']).toBe('application/json')
  })

  it('refreshes Supabase session once on 401 and retries with the updated Bearer token', async () => {
    const { supabase } = await import('./supabase')
    supabase.auth.refreshSession = vi.fn(async () => ({
      data: { session: { access_token: 'refreshed-jwt-token' } },
      error: null,
    }))

    globalThis.fetch = vi
      .fn()
      .mockResolvedValueOnce({
        ok: false,
        status: 401,
        json: async () => ({ error: { code: 'UNAUTHENTICATED', message: 'Expired' } }),
      })
      .mockResolvedValueOnce({
        ok: true,
        status: 200,
        json: async () => ({ id: 'user-1', full_name: 'Student' }),
      })

    const result = await apiRequest('/me')
    expect(result).toEqual({ id: 'user-1', full_name: 'Student' })
    expect(supabase.auth.refreshSession).toHaveBeenCalledTimes(1)
    expect(globalThis.fetch).toHaveBeenCalledTimes(2)
    expect(globalThis.fetch.mock.calls[0][1].headers.Authorization).toBe('Bearer test-jwt-token')
    expect(globalThis.fetch.mock.calls[1][1].headers.Authorization).toBe('Bearer refreshed-jwt-token')
    delete supabase.auth.refreshSession
  })
})
