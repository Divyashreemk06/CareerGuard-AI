import { apiRequest } from './api'

// POST /reports (API_CONTRACT.md §3.11)
export function createReport(payload) {
  return apiRequest('/reports', { method: 'POST', body: payload })
}

// GET /reports (API_CONTRACT.md §3.12)
export function listReports({ page = 1, page_size = 10, status } = {}) {
  return apiRequest('/reports', {
    query: { page, page_size, status },
  })
}

// GET /reports/{report_id} (API_CONTRACT.md §3.13)
export function getReport(reportId) {
  return apiRequest(`/reports/${reportId}`)
}
