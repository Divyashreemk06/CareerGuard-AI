import { apiRequest } from './api'

export function getProfile() {
  return apiRequest('/me')
}

export function updateProfile(changes) {
  return apiRequest('/me', { method: 'PATCH', body: changes })
}

export function deleteAccount(confirmation = 'DELETE') {
  return apiRequest('/me', {
    method: 'DELETE',
    body: { confirmation },
  })
}
