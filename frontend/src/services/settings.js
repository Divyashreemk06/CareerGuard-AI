import { apiRequest } from './api'

export const DEFAULT_SETTINGS = {
  theme_preference: 'system',
  notification_preferences: {
    email_notifications: false,
    security_alerts: false,
    resume_activity_notifications: false,
    job_analysis_notifications: false,
    product_updates: false,
  },
  resume_preferences: {
    default_format: 'pdf',
    default_visibility: 'private',
    include_redaction_reminders: true,
    highlight_missing_sections: true,
  },
  job_detection_preferences: {
    default_risk_display: 'detailed',
    auto_save_history: true,
    job_analysis_notifications: false,
  },
  capabilities: {
    notification_delivery_configured: false,
    email_provider: null,
    push_delivery_configured: false,
    gemini_configured: false,
    resume_storage_configured: true,
    password_change_supported: true,
    account_deletion_supported: true,
  },
}

export function getSettings() {
  return apiRequest('/settings')
}

export function updateSettings(patch) {
  return apiRequest('/settings', { method: 'PATCH', body: patch })
}
