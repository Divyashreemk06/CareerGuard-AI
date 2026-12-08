import { useCallback, useEffect, useState } from 'react'
import {
  deleteResume,
  downloadResume,
  getResume,
  isResumeUnavailableError,
  uploadResume,
} from '../services/resume'
import { getApiErrorMessage } from '../utils/apiErrors'

export const RESUME_UNAVAILABLE_MESSAGE =
  'Resume upload is not available yet. It will work once the backend supports it.'

function toMessage(error) {
  if (isResumeUnavailableError(error)) return RESUME_UNAVAILABLE_MESSAGE
  if (Array.isArray(error?.details) && error.details.length > 0) {
    return error.details.map((d) => d.message).join(' ')
  }
  return getApiErrorMessage(error)
}

/**
 * Loads the current user's resume and exposes upload, download, and remove actions.
 *
 * status: 'loading' | 'ready' | 'unavailable' | 'error'
 * busy: 'uploading' | 'downloading' | 'deleting' | null
 */
export function useResume() {
  const [status, setStatus] = useState('loading')
  const [resume, setResume] = useState(null)
  const [loadError, setLoadError] = useState(null)
  const [reloadKey, setReloadKey] = useState(0)
  const [busy, setBusy] = useState(null)
  const [uploadProgress, setUploadProgress] = useState(0)

  useEffect(() => {
    let cancelled = false
    setStatus('loading')
    setLoadError(null)

    getResume()
      .then((data) => {
        if (cancelled) return
        setResume(data ?? null)
        setStatus('ready')
      })
      .catch((error) => {
        if (cancelled) return
        if (isResumeUnavailableError(error)) {
          setStatus('unavailable')
        } else {
          setLoadError(toMessage(error))
          setStatus('error')
        }
      })

    return () => {
      cancelled = true
    }
  }, [reloadKey])

  const reload = useCallback(() => setReloadKey((key) => key + 1), [])

  const upload = useCallback(async (file) => {
    setBusy('uploading')
    setUploadProgress(0)
    try {
      const saved = await uploadResume(file, {
        onProgress: (pct) => setUploadProgress(pct),
      })
      setResume(saved ?? null)
      return { ok: true, resume: saved ?? null }
    } catch (error) {
      return { ok: false, message: toMessage(error) }
    } finally {
      setBusy(null)
      setUploadProgress(0)
    }
  }, [])

  const download = useCallback(async () => {
    setBusy('downloading')
    try {
      const { blob, fileName } = await downloadResume()
      const objectUrl = window.URL.createObjectURL(blob)
      const anchor = document.createElement('a')
      anchor.href = objectUrl
      anchor.download = resume?.file_name || fileName || 'resume'
      document.body.appendChild(anchor)
      anchor.click()
      anchor.remove()
      window.URL.revokeObjectURL(objectUrl)
      return { ok: true }
    } catch (error) {
      return { ok: false, message: toMessage(error) }
    } finally {
      setBusy(null)
    }
  }, [resume?.file_name])

  const remove = useCallback(async () => {
    setBusy('deleting')
    try {
      await deleteResume()
      setResume(null)
      return { ok: true }
    } catch (error) {
      return { ok: false, message: toMessage(error) }
    } finally {
      setBusy(null)
    }
  }, [])

  return { status, resume, loadError, busy, uploadProgress, reload, upload, download, remove }
}
