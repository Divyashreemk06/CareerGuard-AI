import { apiRequest } from './api'

export function listNotifications({ limit = 20, signal } = {}) {
  return apiRequest('/notifications', { query: { limit }, signal })
}

export function sendTestNotification() {
  return apiRequest('/notifications/test', { method: 'POST' })
}

export function triggerSecurityAlert({ eventType = 'password_changed', detail = null } = {}) {
  return apiRequest('/notifications/security-alert', {
    method: 'POST',
    body: { event_type: eventType, detail },
  })
}

export function markNotificationRead(notificationId) {
  return apiRequest(`/notifications/${notificationId}/read`, { method: 'PATCH' })
}
