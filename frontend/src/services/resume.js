import { apiDownloadBlob, apiRequest, apiUploadWithProgress } from './api'

export class ResumeUnavailableError extends Error {
  constructor() {
    super('Resume upload is not available yet.')
    this.name = 'ResumeUnavailableError'
  }
}

export const isResumeUnavailableError = (error) => error instanceof ResumeUnavailableError

export function getResume({ signal } = {}) {
  return apiRequest('/resume', { signal })
}

export function getParsedResume({ signal } = {}) {
  return apiRequest('/resume/parsed', { signal })
}

export function uploadResume(file, { onProgress, signal } = {}) {
  const formData = new FormData()
  formData.append('file', file)
  return apiUploadWithProgress('/resume/upload', formData, { onProgress, signal })
}

export function downloadResume({ signal } = {}) {
  return apiDownloadBlob('/resume/download', { signal })
}

export function deleteResume() {
  return apiRequest('/resume', { method: 'DELETE' })
}

export function getResumeSkills({ signal } = {}) {
  return apiRequest('/resume/skills', { signal })
}

export function extractResumeSkills({ useGemini = false } = {}) {
  return apiRequest('/resume/skills/extract', {
    method: 'POST',
    body: { use_gemini: Boolean(useGemini) },
  })
}

export function updateResumeSkills(payload) {
  return apiRequest('/resume/skills', {
    method: 'PUT',
    body: payload,
  })
}
