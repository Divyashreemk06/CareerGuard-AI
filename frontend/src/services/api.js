import { supabase } from './supabase'

// Base URL of the FastAPI backend (API_CONTRACT.md §1).
// Use 127.0.0.1 in local dev to avoid Windows IPv6 [::1] resolution conflicts.
export const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL || 'http://127.0.0.1:8000/api/v1'

// Error thrown for every non-2xx response. Mirrors the contract's error format (§1.2):
// { error: { code, message, details? } }
export class ApiError extends Error {
  constructor(status, code, message, details) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
    this.details = details
  }
}

const TOKEN_EXPIRY_SKEW_MS = 30_000
let inFlightRefreshPromise = null

async function refreshAccessToken() {
  if (!supabase || typeof supabase.auth?.refreshSession !== 'function') return null
  if (inFlightRefreshPromise) return inFlightRefreshPromise

  inFlightRefreshPromise = (async () => {
    try {
      const { data, error } = await supabase.auth.refreshSession()
      if (error) return null
      return data.session?.access_token ?? null
    } catch {
      return null
    } finally {
      inFlightRefreshPromise = null
    }
  })()

  return inFlightRefreshPromise
}

export async function getValidAccessToken({ forceRefresh = false } = {}) {
  if (!supabase || typeof supabase.auth?.getSession !== 'function') return null
  if (forceRefresh) return refreshAccessToken()

  const { data } = await supabase.auth.getSession()
  const session = data?.session ?? null
  if (!session) return null

  const expiresAtMs =
    typeof session.expires_at === 'number' ? session.expires_at * 1000 : null
  if (
    !session.access_token ||
    (expiresAtMs !== null && expiresAtMs <= Date.now() + TOKEN_EXPIRY_SKEW_MS)
  ) {
    const refreshed = await refreshAccessToken()
    return refreshed ?? session.access_token ?? null
  }

  return session.access_token
}

/**
 * Generic JSON request helper.
 * Attaches `Authorization: Bearer <access_token>` when a Supabase session exists.
 */
export async function apiRequest(path, { method = 'GET', body, query, signal } = {}) {
  const url = new URL(`${API_BASE_URL}${path}`)
  if (query) {
    Object.entries(query).forEach(([key, value]) => {
      if (value !== undefined && value !== null && value !== '') {
        url.searchParams.set(key, value)
      }
    })
  }

  const isFormData = typeof FormData !== 'undefined' && body instanceof FormData
  const headers = {}
  if (body !== undefined && !isFormData) headers['Content-Type'] = 'application/json'
  const token = await getValidAccessToken()
  if (token) headers.Authorization = `Bearer ${token}`

  const send = async (requestHeaders) => {
    try {
      return await fetch(url, {
        method,
        headers: requestHeaders,
        body: body !== undefined ? (isFormData ? body : JSON.stringify(body)) : undefined,
        signal,
      })
    } catch (err) {
      if (err?.name === 'AbortError') throw err
      throw new ApiError(0, 'NETWORK_ERROR', 'Could not reach the server.')
    }
  }

  let response = await send(headers)

  if (response.status === 401 && token) {
    const refreshedToken = await getValidAccessToken({ forceRefresh: true })
    if (refreshedToken && refreshedToken !== token) {
      response = await send({ ...headers, Authorization: `Bearer ${refreshedToken}` })
    }
  }

  if (response.status === 204) return null

  let payload = null
  try {
    payload = await response.json()
  } catch (err) {
    if (err?.name === 'AbortError') throw err
    // non-JSON body
  }

  if (!response.ok) {
    const err = payload?.error
    throw new ApiError(
      response.status,
      err?.code ?? 'INTERNAL_ERROR',
      err?.message ?? 'Something went wrong.',
      err?.details,
    )
  }

  return payload
}

/**
 * Multipart upload helper with progress callback (0-100) using XMLHttpRequest.
 */
export async function apiUploadWithProgress(path, formData, { onProgress, signal } = {}) {
  const sendUpload = (bearerToken) =>
    new Promise((resolve, reject) => {
      const xhr = new XMLHttpRequest()
      xhr.open('POST', `${API_BASE_URL}${path}`, true)
      if (bearerToken) xhr.setRequestHeader('Authorization', `Bearer ${bearerToken}`)

      const onAbort = () => xhr.abort()
      if (signal) {
        if (signal.aborted) {
          reject(new DOMException('The operation was aborted.', 'AbortError'))
          return
        }
        signal.addEventListener('abort', onAbort, { once: true })
      }

      const cleanup = () => {
        if (signal) signal.removeEventListener('abort', onAbort)
      }

      xhr.upload.onprogress = (event) => {
        if (typeof onProgress === 'function' && event.lengthComputable && event.total > 0) {
          const pct = Math.min(100, Math.max(0, Math.round((event.loaded / event.total) * 100)))
          onProgress(pct)
        }
      }

      xhr.onload = () => {
        cleanup()
        let payload = null
        try {
          payload = xhr.responseText ? JSON.parse(xhr.responseText) : null
        } catch {
          // non-JSON body
        }
        if (xhr.status >= 200 && xhr.status < 300) {
          onProgress?.(100)
          resolve(payload)
        } else {
          const err = payload?.error
          reject(
            new ApiError(
              xhr.status,
              err?.code ?? 'INTERNAL_ERROR',
              err?.message ?? 'Upload failed.',
              err?.details,
            ),
          )
        }
      }

      xhr.onerror = () => {
        cleanup()
        reject(new ApiError(0, 'NETWORK_ERROR', 'Could not reach the server.'))
      }

      xhr.onabort = () => {
        cleanup()
        reject(new DOMException('The operation was aborted.', 'AbortError'))
      }

      xhr.send(formData)
    })

  const token = await getValidAccessToken()
  try {
    return await sendUpload(token)
  } catch (err) {
    if (err instanceof ApiError && err.status === 401 && token) {
      const refreshedToken = await getValidAccessToken({ forceRefresh: true })
      if (refreshedToken && refreshedToken !== token) {
        return sendUpload(refreshedToken)
      }
    }
    throw err
  }
}

/**
 * Authenticated binary download helper returning `{ blob, fileName }`.
 */
export async function apiDownloadBlob(path, { signal } = {}) {
  const sendDownload = async (bearerToken) => {
    const headers = {}
    if (bearerToken) headers.Authorization = `Bearer ${bearerToken}`
    try {
      return await fetch(`${API_BASE_URL}${path}`, {
        method: 'GET',
        headers,
        signal,
      })
    } catch (err) {
      if (err?.name === 'AbortError') throw err
      throw new ApiError(0, 'NETWORK_ERROR', 'Could not reach the server.')
    }
  }

  const token = await getValidAccessToken()
  let response = await sendDownload(token)

  if (response.status === 401 && token) {
    const refreshedToken = await getValidAccessToken({ forceRefresh: true })
    if (refreshedToken && refreshedToken !== token) {
      response = await sendDownload(refreshedToken)
    }
  }

  if (!response.ok) {
    let payload = null
    try {
      payload = await response.json()
    } catch {
      // non-JSON body
    }
    const err = payload?.error
    throw new ApiError(
      response.status,
      err?.code ?? 'INTERNAL_ERROR',
      err?.message ?? 'Could not download file.',
      err?.details,
    )
  }

  const disposition = response.headers.get('Content-Disposition') || ''
  const match = disposition.match(/filename="([^"]+)"/)
  const fileName = match?.[1] || 'resume'
  const blob = await response.blob()
  return { blob, fileName }
}
