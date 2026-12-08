import { apiRequest, apiUploadWithProgress } from './api'

// POST /analyses (API_CONTRACT.md §3.5)
export function createAnalysis(payload) {
  return apiRequest('/analyses', { method: 'POST', body: payload })
}

// POST /analyses/extract-document
export function extractPostingDocument(file, { onProgress, signal } = {}) {
  const formData = new FormData()
  formData.append('file', file)
  return apiUploadWithProgress('/analyses/extract-document', formData, { onProgress, signal })
}

// GET /analyses (API_CONTRACT.md §3.6)
export function listAnalyses({
  page = 1,
  page_size = 10,
  risk_level,
  posting_type,
  from_date,
  to_date,
  search,
} = {}) {
  return apiRequest('/analyses', {
    query: { page, page_size, risk_level, posting_type, from_date, to_date, search },
  })
}

// GET /analyses/{analysis_id} (API_CONTRACT.md §3.7)
export function getAnalysis(analysisId) {
  return apiRequest(`/analyses/${analysisId}`)
}

// DELETE /analyses/{analysis_id} (API_CONTRACT.md §3.8)
export function deleteAnalysis(analysisId) {
  return apiRequest(`/analyses/${analysisId}`, { method: 'DELETE' })
}

// POST /analyses/{analysis_id}/explanation (API_CONTRACT.md §3.9)
export function retryAnalysisExplanation(analysisId) {
  return apiRequest(`/analyses/${analysisId}/explanation`, { method: 'POST' })
}

// PUT /analyses/{analysis_id}/feedback (API_CONTRACT.md §3.10)
export function upsertAnalysisFeedback(analysisId, payload) {
  return apiRequest(`/analyses/${analysisId}/feedback`, { method: 'PUT', body: payload })
}
