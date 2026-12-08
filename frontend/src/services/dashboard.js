import { ApiError, apiRequest } from './api'

// GET /dashboard/summary (API_CONTRACT.md §3.14). Response shape:
// {
//   total_analyses: number,
//   by_risk_level: { low, medium, high },
//   by_posting_type: { job, internship },
//   total_reports: number,
//   recent_analyses: AnalysisSummary[]   // up to 5, newest first (§2.5)
// }
// AnalysisSummary: id, posting_type, job_title, company_name, ml_label,
//   fake_probability, risk_level, red_flag_count, has_feedback, created_at

const isCount = (value) => Number.isInteger(value) && value >= 0

// Guards the UI against a malformed response instead of rendering wrong numbers.
function isValidSummary(data) {
  return (
    data !== null &&
    typeof data === 'object' &&
    isCount(data.total_analyses) &&
    data.by_risk_level !== null &&
    typeof data.by_risk_level === 'object' &&
    isCount(data.by_risk_level.low) &&
    isCount(data.by_risk_level.medium) &&
    isCount(data.by_risk_level.high) &&
    Array.isArray(data.recent_analyses)
  )
}

export async function getDashboardSummary() {
  const data = await apiRequest('/dashboard/summary')
  if (!isValidSummary(data)) {
    throw new ApiError(200, 'INVALID_RESPONSE', 'The server returned an unexpected response.')
  }
  return data
}
