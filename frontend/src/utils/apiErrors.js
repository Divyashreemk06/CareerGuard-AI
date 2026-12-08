import { ApiError } from '../services/api'

// Turns an API error into a short message for the user (error codes: API_CONTRACT.md §1.2).
export function getApiErrorMessage(error) {
  if (error instanceof ApiError) {
    if (error.code === 'NETWORK_ERROR') {
      return 'Could not reach the server. Check your connection and that the backend is running.'
    }
    if (error.status === 401) return 'Your session is no longer valid. Please sign in again.'
    return error.message
  }
  return 'Something went wrong. Please try again.'
}
