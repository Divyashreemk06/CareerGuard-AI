export function formatDate(value, options = { year: 'numeric', month: 'short', day: 'numeric' }) {
  if (!value) return ''
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return ''
  return date.toLocaleDateString(undefined, options)
}

export function formatDateTime(value) {
  if (!value) return ''
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return ''
  return date.toLocaleString(undefined, {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  })
}

export function getMlRiskScore(source) {
  if (!source || typeof source !== 'object') return null
  if (typeof source.ml_risk_score === 'number' && !Number.isNaN(source.ml_risk_score)) {
    return source.ml_risk_score
  }
  if (typeof source.fake_probability === 'number' && !Number.isNaN(source.fake_probability)) {
    return source.fake_probability
  }
  return null
}

export function formatRiskScorePercent(score) {
  if (typeof score !== 'number' || Number.isNaN(score)) return '—'
  return `${Math.round(Math.min(Math.max(score, 0), 1) * 100)}%`
}

export function formatProbabilityPercent(probability) {
  return formatRiskScorePercent(probability)
}
