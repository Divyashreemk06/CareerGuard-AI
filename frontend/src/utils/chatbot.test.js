import test from 'node:test'
import assert from 'node:assert/strict'

import {
  FALLBACK_STARTER_QUESTIONS,
  formatChatError,
  normalizeQueryResponse,
  normalizeSuggestionsResponse,
  sanitizeRoutes,
  sanitizeSuggestions,
} from './chatbot.js'

test('normalizeSuggestionsResponse accepts valid backend payload and falls back on empty starter list', () => {
  const normalized = normalizeSuggestionsResponse({
    greeting: 'Welcome to CareerGuard AI.',
    suggested_questions: ['  What is CareerGuard AI? ', '', null, 'How do I log out?'],
  })
  assert.equal(normalized.greeting, 'Welcome to CareerGuard AI.')
  assert.deepEqual(normalized.starters, ['What is CareerGuard AI?', 'How do I log out?'])

  const emptyList = normalizeSuggestionsResponse({
    greeting: 'Hello!',
    suggested_questions: [],
  })
  assert.deepEqual(emptyList.starters, FALLBACK_STARTER_QUESTIONS)
})

test('normalizeSuggestionsResponse rejects unexpected payloads', () => {
  assert.throws(() => normalizeSuggestionsResponse(null))
  assert.throws(() => normalizeSuggestionsResponse({ greeting: '   ' }))
})

test('normalizeQueryResponse sanitizes match_type, routes, and follow-up questions', () => {
  const valid = normalizeQueryResponse({
    reply: 'Click Logout in the sidebar.',
    match_type: 'faq',
    matched: true,
    topic_id: 'logout',
    confidence: 0.95,
    suggested_routes: [
      { label: 'Open Dashboard', path: '/dashboard' },
      { label: 'Unsafe external', path: 'https://evil.example' },
      { label: '', path: '/analyze' },
    ],
    suggested_questions: ['How do I register and log in?', '  ', 123],
  })

  assert.equal(valid.matchType, 'faq')
  assert.deepEqual(valid.routes, [{ label: 'Open Dashboard', path: '/dashboard' }])
  assert.deepEqual(valid.followUps, ['How do I register and log in?'])

  const unknownMatchType = normalizeQueryResponse({
    reply: 'Fallback text',
    match_type: 'unexpected_type',
  })
  assert.equal(unknownMatchType.matchType, 'fallback')
  assert.throws(() => normalizeQueryResponse({}))
})

test('formatChatError handles 401, 422, 429, network, and unexpected errors', () => {
  const fallbackFormatter = (err) => {
    if (err.code === 'NETWORK_ERROR') return 'Network unreachable.'
    if (err.status === 401) return 'Session expired.'
    return err.message || 'Generic API error'
  }

  const err422 = {
    name: 'ApiError',
    status: 422,
    code: 'VALIDATION_ERROR',
    message: 'Request validation failed.',
    details: [{ field: 'message', message: 'String should have at least 1 character' }],
  }
  assert.equal(formatChatError(err422, fallbackFormatter), 'String should have at least 1 character')

  const err429 = {
    name: 'ApiError',
    status: 429,
    code: 'RATE_LIMITED',
    message: 'Chatbot rate limit of 30 requests per minute reached.',
  }
  assert.equal(
    formatChatError(err429, fallbackFormatter),
    'Chatbot rate limit of 30 requests per minute reached.',
  )

  const err401 = { name: 'ApiError', status: 401, code: 'UNAUTHENTICATED', message: 'Expired' }
  assert.equal(formatChatError(err401, fallbackFormatter), 'Session expired.')

  const errNet = { name: 'ApiError', status: 0, code: 'NETWORK_ERROR', message: 'Network fail' }
  assert.equal(formatChatError(errNet, fallbackFormatter), 'Network unreachable.')

  assert.equal(
    formatChatError(new Error('Invalid JSON'), fallbackFormatter),
    'Could not get a response. Please try again.',
  )
})

test('sanitizeSuggestions and sanitizeRoutes enforce allowlist and reject unsafe/malformed values', () => {
  assert.deepEqual(sanitizeSuggestions('not-an-array'), [])
  assert.deepEqual(
    sanitizeRoutes([
      { label: 'Valid dashboard', path: '/dashboard' },
      { label: 'Valid analyze', path: '/analyze' },
      { label: 'Valid analyses', path: '/analyses' },
      { label: 'Valid reports', path: '/reports' },
      { label: 'Valid career', path: '/career' },
      { label: 'Valid profile', path: '/profile' },
      { label: 'Valid settings', path: '/settings' },
      { label: 'Protocol relative', path: '//evil.example' },
      { label: 'External', path: 'https://evil.example/dashboard' },
      { label: 'Script', path: 'javascript:alert(1)' },
      { label: 'Query injection', path: '/dashboard?next=https://evil.example' },
      { label: 'Hash injection', path: '/dashboard#admin' },
      { label: 'Traversal', path: '/dashboard/../login' },
      { label: 'Whitespace padded', path: ' /dashboard ' },
      { label: 'Unknown route', path: '/admin/stats' },
    ]),
    [
      { label: 'Valid dashboard', path: '/dashboard' },
      { label: 'Valid analyze', path: '/analyze' },
      { label: 'Valid analyses', path: '/analyses' },
      { label: 'Valid reports', path: '/reports' },
      { label: 'Valid career', path: '/career' },
      { label: 'Valid profile', path: '/profile' },
      { label: 'Valid settings', path: '/settings' },
    ],
  )
})
