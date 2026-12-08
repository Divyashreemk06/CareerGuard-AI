import { apiRequest } from './api'

// GET /chatbot/suggestions (API_CONTRACT.md §3.18)
export function getChatbotSuggestions({ signal } = {}) {
  return apiRequest('/chatbot/suggestions', { signal })
}

// POST /chatbot/query (API_CONTRACT.md §3.19)
export function sendChatbotQuery(message, { signal } = {}) {
  return apiRequest('/chatbot/query', {
    method: 'POST',
    body: { message },
    signal,
  })
}
