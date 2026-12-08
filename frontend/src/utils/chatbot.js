export const MAX_MESSAGE_LENGTH = 500

export const FALLBACK_WELCOME =
  'Hi! Ask me how to submit postings, understand risk levels and red flags, check your history, submit feedback, or file reports.'

export const FALLBACK_STARTER_QUESTIONS = [
  'What is CareerGuard AI?',
  'How do I analyze a posting?',
  'What do low, medium, and high risk mean?',
  'What are red flags?',
  'How do I view analysis details?',
  'How do I submit feedback?',
]

export const MATCH_TYPE_META = {
  faq: { label: 'Portal Guide', variant: 'teal' },
  greeting: { label: 'Welcome', variant: 'brand' },
  out_of_scope: { label: 'Scope Notice', variant: 'medium' },
  fallback: { label: 'Clarification', variant: 'neutral' },
}

export function sanitizeSuggestions(rawList) {
  if (!Array.isArray(rawList)) return []
  return rawList
    .filter((item) => typeof item === 'string' && item.trim().length > 0)
    .map((item) => item.trim())
}

export const ALLOWED_CHATBOT_ROUTES = new Set([
  '/dashboard',
  '/analyze',
  '/analyses',
  '/reports',
  '/career',
  '/profile',
  '/settings',
])

export function sanitizeRoutes(rawRoutes) {
  if (!Array.isArray(rawRoutes)) return []
  return rawRoutes.filter((route) => {
    if (!route || typeof route.label !== 'string' || !route.label.trim()) return false
    if (typeof route.path !== 'string') return false
    const trimmedPath = route.path.trim()
    if (trimmedPath !== route.path) return false
    if (trimmedPath.startsWith('//')) return false
    return ALLOWED_CHATBOT_ROUTES.has(trimmedPath)
  })
}

export function normalizeSuggestionsResponse(data) {
  if (!data || typeof data.greeting !== 'string' || !data.greeting.trim()) {
    throw new Error('Unexpected suggestions response')
  }
  const starters = sanitizeSuggestions(data.suggested_questions)
  return {
    greeting: data.greeting,
    starters: starters.length > 0 ? starters : FALLBACK_STARTER_QUESTIONS,
  }
}

export function normalizeQueryResponse(res) {
  if (!res || typeof res.reply !== 'string' || !res.reply.trim()) {
    throw new Error('Unexpected chatbot response')
  }
  return {
    reply: res.reply,
    matchType: Object.hasOwn(MATCH_TYPE_META, res.match_type) ? res.match_type : 'fallback',
    routes: sanitizeRoutes(res.suggested_routes),
    followUps: sanitizeSuggestions(res.suggested_questions),
  }
}

export function formatChatError(error, fallbackFormatter) {
  if (error && error.name === 'ApiError') {
    if (error.status === 422 && Array.isArray(error.details) && error.details.length > 0) {
      return error.details[0]?.message || fallbackFormatter(error)
    }
    if (error.status === 429) {
      return error.message || 'Rate limit reached. Please wait a moment before sending another question.'
    }
    return fallbackFormatter(error)
  }
  return 'Could not get a response. Please try again.'
}
