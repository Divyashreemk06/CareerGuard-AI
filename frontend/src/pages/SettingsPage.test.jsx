import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { ThemeProvider } from '../context/ThemeContext'
import { useAuth } from '../hooks/useAuth'
import { deleteAccount, getProfile } from '../services/profile'
import {
  listNotifications,
  markNotificationRead,
  sendTestNotification,
  triggerSecurityAlert,
} from '../services/notifications'
import { DEFAULT_SETTINGS, getSettings, updateSettings } from '../services/settings'
import SettingsPage from './SettingsPage'

const mockNavigate = vi.fn()
const mockSignOut = vi.fn()
const mockReauthAndChangePw = vi.fn()

vi.mock('react-router-dom', async () => {
  const actual = await vi.importActual('react-router-dom')
  return {
    ...actual,
    useNavigate: () => mockNavigate,
  }
})

vi.mock('../hooks/useAuth', () => ({
  useAuth: vi.fn(),
}))

vi.mock('../services/profile', () => ({
  getProfile: vi.fn(),
  deleteAccount: vi.fn(),
}))

vi.mock('../services/notifications', () => ({
  listNotifications: vi.fn(),
  sendTestNotification: vi.fn(),
  triggerSecurityAlert: vi.fn(),
  markNotificationRead: vi.fn(),
}))

vi.mock('../services/settings', async () => {
  const actual = await vi.importActual('../services/settings')
  return {
    ...actual,
    getSettings: vi.fn(),
    updateSettings: vi.fn(),
  }
})

function renderSettings() {
  return render(
    <ThemeProvider>
      <MemoryRouter>
        <SettingsPage />
      </MemoryRouter>
    </ThemeProvider>,
  )
}

describe('SettingsPage', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    window.localStorage.clear()
    document.documentElement.classList.remove('dark')
    listNotifications.mockResolvedValue({
      items: [],
      total: 0,
      unread_count: 0,
      schema_ready: true,
      delivery_configured: false,
      email_provider: null,
      push_delivery_configured: false,
    })
    triggerSecurityAlert.mockResolvedValue(null)

    useAuth.mockReturnValue({
      user: { id: 'u1', email: 'student@example.com', created_at: '2026-12-01T10:00:00Z' },
      session: { expires_at: 1800000000 },
      signOut: mockSignOut,
      reauthenticateAndUpdatePassword: mockReauthAndChangePw,
    })
    getProfile.mockResolvedValue({
      id: 'u1',
      email: 'student@example.com',
      full_name: 'Rohan Kulkarni',
      role: 'user',
      created_at: '2026-12-01T10:00:00Z',
    })
    getSettings.mockResolvedValue(DEFAULT_SETTINGS)
    mockSignOut.mockResolvedValue({ error: null })
  })

  it('changes theme to dark mode, applies html.dark class, and persists preference', async () => {
    const user = userEvent.setup()
    updateSettings.mockResolvedValueOnce({
      ...DEFAULT_SETTINGS,
      theme_preference: 'dark',
    })

    renderSettings()
    await screen.findByText('student@example.com')

    await user.click(screen.getByRole('button', { name: /appearance/i }))
    await user.click(screen.getByRole('button', { name: /dark mode/i }))

    await waitFor(() => {
      expect(updateSettings).toHaveBeenCalledWith({ theme_preference: 'dark' })
    })
    expect(document.documentElement.classList.contains('dark')).toBe(true)
    expect(window.localStorage.getItem('cg_theme_preference')).toBe('dark')
  })

  it('saves notification toggles and clearly states when delivery service is unavailable', async () => {
    const user = userEvent.setup()
    updateSettings.mockResolvedValueOnce({
      ...DEFAULT_SETTINGS,
      notification_preferences: {
        ...DEFAULT_SETTINGS.notification_preferences,
        security_alerts: true,
      },
    })

    renderSettings()
    await screen.findByText('student@example.com')

    await user.click(screen.getByRole('button', { name: /^notifications$/i }))
    expect(screen.getByText(/delivery service not configured/i)).toBeInTheDocument()

    const securitySwitch = screen.getByRole('switch', { name: /security alerts/i })
    await user.click(securitySwitch)

    await waitFor(() => {
      expect(updateSettings).toHaveBeenCalledWith({
        notification_preferences: { security_alerts: true },
      })
    })
  })

  it('validates and updates password through Supabase Auth', async () => {
    const user = userEvent.setup()
    mockReauthAndChangePw.mockResolvedValueOnce({ data: {}, error: null })

    renderSettings()
    await screen.findByText('student@example.com')

    await user.type(screen.getByLabelText(/current password/i), 'OldPass123')
    await user.type(screen.getByLabelText(/^new password$/i), 'NewPass456')
    await user.type(screen.getByLabelText(/confirm new password/i), 'NewPass456')
    await user.click(screen.getByRole('button', { name: /update password/i }))

    await waitFor(() => {
      expect(mockReauthAndChangePw).toHaveBeenCalledWith('OldPass123', 'NewPass456')
    })
    expect(await screen.findByText(/password has been updated securely/i)).toBeInTheDocument()
  })

  it('requires explicit DELETE confirmation before deleting account and signs out', async () => {
    const user = userEvent.setup()
    deleteAccount.mockResolvedValueOnce(null)

    renderSettings()
    await screen.findByText('student@example.com')

    await user.click(screen.getByRole('button', { name: /delete account/i }))
    const confirmButton = screen.getByRole('button', { name: /permanently delete account/i })
    expect(confirmButton).toBeDisabled()

    await user.type(screen.getByLabelText(/type delete to confirm/i), 'DELETE')
    expect(confirmButton).toBeEnabled()
    await user.click(confirmButton)

    await waitFor(() => {
      expect(deleteAccount).toHaveBeenCalledWith('DELETE')
      expect(mockSignOut).toHaveBeenCalled()
      expect(mockNavigate).toHaveBeenCalledWith('/login', { replace: true })
    })
  })

  it('persists resume and job detection preferences', async () => {
    const user = userEvent.setup()
    updateSettings.mockResolvedValueOnce({
      ...DEFAULT_SETTINGS,
      job_detection_preferences: {
        ...DEFAULT_SETTINGS.job_detection_preferences,
        auto_save_history: false,
      },
    })

    renderSettings()
    await screen.findByText('student@example.com')

    await user.click(screen.getByRole('button', { name: /job detection/i }))
    await user.click(screen.getByRole('switch', { name: /save analysis history automatically/i }))

    await waitFor(() => {
      expect(updateSettings).toHaveBeenCalledWith({
        job_detection_preferences: { auto_save_history: false },
      })
    })
  })

  it('supports light and system themes, sign out, and resume preference persistence', async () => {
    const user = userEvent.setup()
    updateSettings
      .mockResolvedValueOnce({ ...DEFAULT_SETTINGS, theme_preference: 'light' })
      .mockResolvedValueOnce({ ...DEFAULT_SETTINGS, theme_preference: 'system' })
      .mockResolvedValueOnce({
        ...DEFAULT_SETTINGS,
        resume_preferences: { ...DEFAULT_SETTINGS.resume_preferences, default_format: 'docx' },
      })

    renderSettings()
    await screen.findByText('student@example.com')

    await user.click(screen.getByRole('button', { name: /appearance/i }))
    await user.click(screen.getByRole('button', { name: /light mode/i }))
    await waitFor(() => expect(window.localStorage.getItem('cg_theme_preference')).toBe('light'))
    expect(document.documentElement.classList.contains('dark')).toBe(false)

    await user.click(screen.getByRole('button', { name: /system default/i }))
    await waitFor(() => expect(window.localStorage.getItem('cg_theme_preference')).toBe('system'))

    await user.click(screen.getByRole('button', { name: /resume preferences/i }))
    await user.selectOptions(screen.getByLabelText(/default resume format/i), 'docx')
    await waitFor(() => {
      expect(updateSettings).toHaveBeenLastCalledWith({
        resume_preferences: { default_format: 'docx' },
      })
    })

    await user.click(screen.getByRole('button', { name: /^account$/i }))
    await user.click(screen.getByRole('button', { name: /sign out/i }))
    expect(await screen.findByText('Are you sure you want to log out?')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: /^cancel$/i }))
    expect(mockSignOut).not.toHaveBeenCalled()

    await user.click(screen.getByRole('button', { name: /sign out/i }))
    await user.click(screen.getByRole('button', { name: /^log out$/i }))
    await waitFor(() => {
      expect(mockSignOut).toHaveBeenCalled()
      expect(mockNavigate).toHaveBeenCalledWith('/login', { replace: true })
    })
  })

  it('displays email provider status, push readiness as not enabled, test email queue, and notification history', async () => {
    const user = userEvent.setup()
    getSettings.mockResolvedValueOnce({
      ...DEFAULT_SETTINGS,
      notification_preferences: {
        ...DEFAULT_SETTINGS.notification_preferences,
        email_notifications: true,
      },
      capabilities: {
        ...DEFAULT_SETTINGS.capabilities,
        notification_delivery_configured: true,
        email_provider: 'resend',
        push_delivery_configured: false,
      },
    })
    listNotifications.mockResolvedValue({
      items: [
        {
          id: 'notif-1',
          category: 'security_alerts',
          channel: 'email',
          dedupe_key: 'sec-1',
          title: 'Security Alert: Password Changed',
          message: 'Password updated on account.',
          delivery_status: 'sent',
          is_read: false,
          created_at: '2026-12-08T00:00:00Z',
        },
      ],
      total: 1,
      unread_count: 1,
      schema_ready: true,
      delivery_configured: true,
      email_provider: 'resend',
      push_delivery_configured: false,
    })
    sendTestNotification.mockResolvedValueOnce({
      notification: { id: 'notif-2', delivery_status: 'queued' },
      delivery_configured: true,
      email_provider: 'resend',
      dispatched: true,
      deduplicated: false,
      status_message: 'Test email queued for background delivery; refresh history for confirmed provider status.',
    })
    markNotificationRead.mockResolvedValueOnce({
      id: 'notif-1',
      category: 'security_alerts',
      channel: 'email',
      dedupe_key: 'sec-1',
      title: 'Security Alert: Password Changed',
      message: 'Password updated on account.',
      delivery_status: 'sent',
      is_read: true,
      created_at: '2026-12-08T00:00:00Z',
    })

    renderSettings()
    await screen.findByText('student@example.com')

    await user.click(screen.getByRole('button', { name: /^notifications$/i }))
    expect(await screen.findByText(/email active \(resend\)/i)).toBeInTheDocument()
    expect(screen.getByText('Browser Push Notifications')).toBeInTheDocument()
    expect(screen.getByText(/push delivery disabled/i)).toBeInTheDocument()
    expect(await screen.findByText('Security Alert: Password Changed')).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: /send test email/i }))
    expect(await screen.findByText(/test email queued for background delivery/i)).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: /mark read/i }))
    await waitFor(() => {
      expect(markNotificationRead).toHaveBeenCalledWith('notif-1')
    })
  })
})
