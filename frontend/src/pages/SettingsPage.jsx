import { useEffect, useState } from 'react'
import {
  Bell,
  FileText,
  HelpCircle,
  KeyRound,
  LogOut,
  Monitor,
  Moon,
  ScanSearch,
  Shield,
  Sun,
  Trash2,
  User,
} from 'lucide-react'
import { Link, useNavigate } from 'react-router-dom'
import Alert from '../components/Alert'
import FormField from '../components/FormField'
import SubmitButton from '../components/SubmitButton'
import {
  Badge,
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
  ConfirmDialog,
  Modal,
  Skeleton,
} from '../components/ui'
import { useTheme } from '../context/ThemeContext'
import { useOptionalUserData } from '../context/UserDataContext'
import { useAuth } from '../hooks/useAuth'
import { deleteAccount, getProfile } from '../services/profile'
import {
  listNotifications,
  markNotificationRead,
  sendTestNotification,
  triggerSecurityAlert,
} from '../services/notifications'
import { DEFAULT_SETTINGS, getSettings, updateSettings } from '../services/settings'
import { getApiErrorMessage } from '../utils/apiErrors'
import { getAuthErrorMessage } from '../utils/authErrors'
import {
  PASSWORD_MIN_LENGTH,
  hasErrors,
  validateConfirmPassword,
  validateLoginPassword,
  validateNewPassword,
} from '../utils/validation'

const SECTIONS = [
  { id: 'account', label: 'Account', icon: User },
  { id: 'appearance', label: 'Appearance', icon: Sun },
  { id: 'notifications', label: 'Notifications', icon: Bell },
  { id: 'security', label: 'Privacy & Security', icon: Shield },
  { id: 'resume', label: 'Resume Preferences', icon: FileText },
  { id: 'detection', label: 'Job Detection', icon: ScanSearch },
  { id: 'support', label: 'Help & Support', icon: HelpCircle },
]

function ToggleRow({ id, label, description, checked, disabled, onChange }) {
  return (
    <div className="flex items-start justify-between gap-4 py-3 first:pt-0 last:pb-0">
      <div className="min-w-0">
        <label htmlFor={id} className="block text-sm font-medium text-slate-900">
          {label}
        </label>
        {description && <p className="mt-0.5 text-xs text-slate-500">{description}</p>}
      </div>
      <button
        id={id}
        type="button"
        role="switch"
        aria-checked={Boolean(checked)}
        disabled={disabled}
        onClick={() => onChange(!checked)}
        className={`relative inline-flex h-6 w-11 shrink-0 cursor-pointer items-center rounded-full border-2 border-transparent transition focus:outline-none focus-visible:ring-2 focus-visible:ring-brand-500 focus-visible:ring-offset-2 disabled:cursor-not-allowed disabled:opacity-60 ${
          checked ? 'bg-brand-600' : 'bg-slate-300'
        }`}
      >
        <span className="sr-only">{label}</span>
        <span
          className={`pointer-events-none inline-block h-5 w-5 transform rounded-full bg-white shadow-xs transition ${
            checked ? 'translate-x-5' : 'translate-x-0'
          }`}
        />
      </button>
    </div>
  )
}

export default function SettingsPage() {
  const { user, session, signOut, reauthenticateAndUpdatePassword } = useAuth()
  const { themePreference, setThemePreference } = useTheme()
  const userData = useOptionalUserData()
  const navigate = useNavigate()

  const [activeSection, setActiveSection] = useState('account')
  const [profile, setProfile] = useState(userData?.profile ?? null)
  const [settings, setSettings] = useState(userData?.settings ?? DEFAULT_SETTINGS)
  const [loading, setLoading] = useState(true)
  const [loadError, setLoadError] = useState(null)
  const [reloadKey, setReloadKey] = useState(0)

  const [savingSection, setSavingSection] = useState(null)
  const [sectionNotice, setSectionNotice] = useState(null)
  const [sectionError, setSectionError] = useState(null)

  // Password change state
  const [currentPassword, setCurrentPassword] = useState('')
  const [newPassword, setNewPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [pwErrors, setPwErrors] = useState({})
  const [pwFormError, setPwFormError] = useState(null)
  const [pwSuccess, setPwSuccess] = useState(null)
  const [changingPw, setChangingPw] = useState(false)

  // Sign out / delete account state
  const [signOutConfirmOpen, setSignOutConfirmOpen] = useState(false)
  const [signingOut, setSigningOut] = useState(false)
  const [signOutError, setSignOutError] = useState(null)
  const [deleteOpen, setDeleteOpen] = useState(false)
  const [deleteConfirmText, setDeleteConfirmText] = useState('')
  const [deleteError, setDeleteError] = useState(null)
  const [deletingAccount, setDeletingAccount] = useState(false)

  // Notification delivery history & test state
  const [notifHistory, setNotifHistory] = useState(null)
  const [notifLoading, setNotifLoading] = useState(false)
  const [sendingTestEmail, setSendingTestEmail] = useState(false)
  const [testEmailResult, setTestEmailResult] = useState(null)

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setLoadError(null)

    Promise.all([getSettings(), getProfile().catch(() => null)])
      .then(([settingsData, profileData]) => {
        if (cancelled) return
        if (!settingsData || typeof settingsData !== 'object') {
          setLoadError('Received an invalid settings response from the server.')
          return
        }
        setSettings(settingsData)
        if (settingsData.theme_preference) {
          setThemePreference(settingsData.theme_preference)
        }
        if (profileData && typeof profileData === 'object') {
          setProfile(profileData)
          userData?.setProfile?.(profileData)
        }
      })
      .catch((err) => {
        if (!cancelled) setLoadError(getApiErrorMessage(err))
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })

    return () => {
      cancelled = true
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [reloadKey])

  async function persistSettings(patch, sectionName, successMessage) {
    setSavingSection(sectionName)
    setSectionNotice(null)
    setSectionError(null)
    try {
      const updated = userData?.saveSettings
        ? await userData.saveSettings(patch)
        : await updateSettings(patch)
      if (!updated || typeof updated !== 'object') {
        throw new Error('Invalid settings response.')
      }
      setSettings(updated)
      if (updated.theme_preference) {
        setThemePreference(updated.theme_preference)
      }
      setSectionNotice(successMessage)
    } catch (err) {
      setSectionError(getApiErrorMessage(err))
    } finally {
      setSavingSection(null)
    }
  }

  async function handleThemeChange(nextTheme) {
    setThemePreference(nextTheme)
    await persistSettings(
      { theme_preference: nextTheme },
      'appearance',
      `Theme set to ${nextTheme}.`,
    )
  }

  async function handleNotificationToggle(key, nextValue) {
    const nextPrefs = {
      ...settings.notification_preferences,
      [key]: nextValue,
    }
    await persistSettings(
      { notification_preferences: { [key]: nextValue } },
      'notifications',
      settings.capabilities?.notification_delivery_configured
        ? 'Notification preferences saved.'
        : 'Notification preference saved to your account.',
    )
    setSettings((prev) => ({
      ...prev,
      notification_preferences: prev.notification_preferences || nextPrefs,
    }))
  }

  async function handleResumePrefChange(patch) {
    await persistSettings(
      { resume_preferences: patch },
      'resume',
      'Resume preferences updated.',
    )
  }

  async function handleDetectionPrefChange(patch) {
    await persistSettings(
      { job_detection_preferences: patch },
      'detection',
      'Job detection preferences updated.',
    )
  }

  async function handlePasswordSubmit(event) {
    event.preventDefault()
    const nextErrors = {
      currentPassword: validateLoginPassword(currentPassword),
      newPassword: validateNewPassword(newPassword),
      confirmPassword: validateConfirmPassword(newPassword, confirmPassword),
    }
    if (!nextErrors.newPassword && currentPassword && newPassword === currentPassword) {
      nextErrors.newPassword = 'New password must differ from your current password.'
    }
    setPwErrors(nextErrors)
    if (hasErrors(nextErrors)) return

    setChangingPw(true)
    setPwFormError(null)
    setPwSuccess(null)
    const { error } = await reauthenticateAndUpdatePassword(currentPassword, newPassword)
    setChangingPw(false)

    if (error) {
      setPwFormError(getAuthErrorMessage(error))
      return
    }
    setCurrentPassword('')
    setNewPassword('')
    setConfirmPassword('')
    setPwSuccess('Your password has been updated securely via Supabase Authentication.')
    triggerSecurityAlert({ eventType: 'password_changed' }).catch(() => {})
  }

  useEffect(() => {
    if (activeSection !== 'notifications') return undefined
    const controller = new AbortController()
    setNotifLoading(true)
    listNotifications({ limit: 15, signal: controller.signal })
      .then((data) => {
        if (!controller.signal.aborted && data) setNotifHistory(data)
      })
      .catch(() => {})
      .finally(() => {
        if (!controller.signal.aborted) setNotifLoading(false)
      })
    return () => controller.abort()
  }, [activeSection])

  async function handleSendTestEmail() {
    setSendingTestEmail(true)
    setTestEmailResult(null)
    setSectionError(null)
    try {
      const res = await sendTestNotification()
      setTestEmailResult(res)
      const updatedList = await listNotifications({ limit: 15 }).catch(() => null)
      if (updatedList) setNotifHistory(updatedList)
    } catch (err) {
      setSectionError(getApiErrorMessage(err))
    } finally {
      setSendingTestEmail(false)
    }
  }

  async function handleMarkRead(notificationId) {
    try {
      const updated = await markNotificationRead(notificationId)
      setNotifHistory((prev) =>
        prev
          ? {
              ...prev,
              items: prev.items.map((item) => (item.id === notificationId ? updated : item)),
              unread_count: Math.max(0, (prev.unread_count || 1) - 1),
            }
          : prev,
      )
    } catch {
      // Non-blocking
    }
  }

  async function handleSignOut() {
    setSigningOut(true)
    setSignOutError(null)
    const { error } = await signOut()
    if (error) {
      setSignOutError(getAuthErrorMessage(error))
      setSigningOut(false)
      return
    }
    setSignOutConfirmOpen(false)
    navigate('/login', { replace: true })
  }

  async function handleDeleteAccountConfirm(event) {
    event.preventDefault()
    if (deleteConfirmText.trim() !== 'DELETE') {
      setDeleteError('Type DELETE in all caps to confirm account deletion.')
      return
    }

    setDeletingAccount(true)
    setDeleteError(null)
    try {
      await deleteAccount('DELETE')
      setDeleteOpen(false)
      await signOut()
      navigate('/login', { replace: true })
    } catch (err) {
      setDeleteError(getApiErrorMessage(err))
      setDeletingAccount(false)
    }
  }

  const displayEmail = profile?.email || user?.email || ''
  const createdAtRaw = profile?.created_at || user?.created_at
  const memberSince = createdAtRaw
    ? new Date(createdAtRaw).toLocaleDateString(undefined, {
        year: 'numeric',
        month: 'long',
        day: 'numeric',
      })
    : 'Unavailable'
  const sessionExpiry = session?.expires_at
    ? new Date(session.expires_at * 1000).toLocaleString()
    : 'Active session'

  if (loading) {
    return (
      <div role="status" aria-busy="true" className="mx-auto max-w-5xl space-y-6">
        <span className="sr-only">Loading your settings…</span>
        <Skeleton className="h-8 w-44" />
        <div className="grid gap-6 lg:grid-cols-12">
          <Skeleton className="h-64 w-full lg:col-span-4" />
          <Skeleton className="h-80 w-full lg:col-span-8" />
        </div>
      </div>
    )
  }

  if (loadError) {
    return (
      <div className="mx-auto max-w-3xl space-y-4">
        <h1 className="text-2xl font-semibold tracking-tight text-slate-900">Settings</h1>
        <Alert variant="error">{loadError}</Alert>
        <button
          type="button"
          onClick={() => setReloadKey((k) => k + 1)}
          className="rounded-xl border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-700 transition hover:bg-slate-50"
        >
          Try again
        </button>
      </div>
    )
  }

  return (
    <div className="mx-auto max-w-5xl space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight text-slate-900">Settings</h1>
        <p className="mt-1 text-sm text-slate-500">
          Manage your account, appearance, notifications, security, and CareerGuard workspace preferences.
        </p>
      </div>

      {sectionNotice && <Alert variant="success">{sectionNotice}</Alert>}
      {sectionError && <Alert variant="error">{sectionError}</Alert>}
      {signOutError && <Alert variant="error">{signOutError}</Alert>}

      <div className="grid gap-6 lg:grid-cols-12">
        {/* Settings section navigation */}
        <nav aria-label="Settings sections" className="lg:col-span-4">
          <Card>
            <CardContent className="space-y-1 p-2.5 sm:p-3">
              {SECTIONS.map((sec) => {
                const Icon = sec.icon
                const active = activeSection === sec.id
                return (
                  <button
                    key={sec.id}
                    type="button"
                    onClick={() => {
                      setActiveSection(sec.id)
                      setSectionNotice(null)
                      setSectionError(null)
                    }}
                    className={`flex w-full items-center gap-3 rounded-xl px-3.5 py-2.5 text-left text-sm font-medium transition focus:outline-none focus-visible:ring-2 focus-visible:ring-brand-500 ${
                      active
                        ? 'bg-navy-900 text-white'
                        : 'text-slate-600 hover:bg-slate-100 hover:text-slate-900'
                    }`}
                  >
                    <Icon
                      className={`h-4 w-4 shrink-0 ${active ? 'text-teal-300' : 'text-slate-400'}`}
                      aria-hidden="true"
                    />
                    <span>{sec.label}</span>
                  </button>
                )
              })}
            </CardContent>
          </Card>
        </nav>

        {/* Active settings section */}
        <div className="space-y-6 lg:col-span-8">
          {activeSection === 'account' && (
            <>
              <Card aria-labelledby="account-settings-heading">
                <CardHeader>
                  <CardTitle id="account-settings-heading">Account Information</CardTitle>
                  <CardDescription>
                    Identity details managed via Supabase Authentication and your profile.
                  </CardDescription>
                </CardHeader>
                <CardContent className="space-y-5">
                  <dl className="grid gap-4 text-sm sm:grid-cols-2">
                    <div>
                      <dt className="text-xs font-medium uppercase tracking-wide text-slate-400">
                        Account Email
                      </dt>
                      <dd className="mt-1 font-medium text-slate-900">{displayEmail}</dd>
                    </div>
                    <div>
                      <dt className="text-xs font-medium uppercase tracking-wide text-slate-400">
                        Member Since
                      </dt>
                      <dd className="mt-1 font-medium text-slate-900">{memberSince}</dd>
                    </div>
                    <div>
                      <dt className="text-xs font-medium uppercase tracking-wide text-slate-400">
                        Full Name
                      </dt>
                      <dd className="mt-1 font-medium text-slate-900">
                        {profile?.full_name?.trim() || 'Not set'}
                      </dd>
                    </div>
                    <div>
                      <dt className="text-xs font-medium uppercase tracking-wide text-slate-400">
                        Account Role
                      </dt>
                      <dd className="mt-1">
                        <Badge variant={profile?.role === 'admin' ? 'teal' : 'brand'} className="capitalize">
                          {profile?.role || 'user'}
                        </Badge>
                      </dd>
                    </div>
                  </dl>

                  <div className="flex flex-wrap items-center gap-3 border-t border-slate-100 pt-4">
                    <Link
                      to="/profile"
                      className="inline-flex items-center gap-2 rounded-xl bg-brand-600 px-4 py-2 text-sm font-semibold text-white transition hover:bg-brand-700"
                    >
                      <User className="h-4 w-4" aria-hidden="true" />
                      Update Full Name in Profile
                    </Link>
                    <button
                      type="button"
                      onClick={() => {
                        setSignOutError(null)
                        setSignOutConfirmOpen(true)
                      }}
                      disabled={signingOut}
                      className="inline-flex items-center gap-2 rounded-xl border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-700 transition hover:bg-slate-50 disabled:opacity-60"
                    >
                      <LogOut className="h-4 w-4" aria-hidden="true" />
                      {signingOut ? 'Signing out…' : 'Sign Out'}
                    </button>
                  </div>
                </CardContent>
              </Card>

              <Card aria-labelledby="account-password-heading">
                <CardHeader>
                  <CardTitle id="account-password-heading" className="flex items-center gap-2">
                    <KeyRound className="h-4 w-4 text-brand-600" aria-hidden="true" />
                    Change Password
                  </CardTitle>
                  <CardDescription>
                    Updates your credentials directly in Supabase Authentication. Passwords are
                    never stored in the application database.
                  </CardDescription>
                </CardHeader>
                <CardContent>
                  <form onSubmit={handlePasswordSubmit} noValidate className="space-y-4">
                    {pwSuccess && <Alert variant="success">{pwSuccess}</Alert>}
                    {pwFormError && <Alert variant="error">{pwFormError}</Alert>}
                    <FormField
                      label="Current Password"
                      name="current_password"
                      type="password"
                      autoComplete="current-password"
                      value={currentPassword}
                      onChange={(e) => {
                        setCurrentPassword(e.target.value)
                        setPwErrors((p) => ({ ...p, currentPassword: null }))
                      }}
                      error={pwErrors.currentPassword}
                      disabled={changingPw}
                    />
                    <FormField
                      label="New Password"
                      name="new_password"
                      type="password"
                      autoComplete="new-password"
                      value={newPassword}
                      onChange={(e) => {
                        setNewPassword(e.target.value)
                        setPwErrors((p) => ({ ...p, newPassword: null }))
                      }}
                      error={pwErrors.newPassword}
                      hint={`Minimum ${PASSWORD_MIN_LENGTH} characters with at least one letter and one number.`}
                      disabled={changingPw}
                    />
                    <FormField
                      label="Confirm New Password"
                      name="confirm_new_password"
                      type="password"
                      autoComplete="new-password"
                      value={confirmPassword}
                      onChange={(e) => {
                        setConfirmPassword(e.target.value)
                        setPwErrors((p) => ({ ...p, confirmPassword: null }))
                      }}
                      error={pwErrors.confirmPassword}
                      disabled={changingPw}
                    />
                    <div className="sm:w-52">
                      <SubmitButton loading={changingPw} loadingLabel="Updating…">
                        Update Password
                      </SubmitButton>
                    </div>
                  </form>
                </CardContent>
              </Card>

              <Card aria-labelledby="danger-zone-heading">
                <CardHeader>
                  <CardTitle id="danger-zone-heading" className="text-rose-600">
                    Delete Account
                  </CardTitle>
                  <CardDescription>
                    Permanently deletes your Supabase Auth user, profile, analyses, red flags,
                    feedback, and reports.
                  </CardDescription>
                </CardHeader>
                <CardContent>
                  <button
                    type="button"
                    onClick={() => {
                      setDeleteConfirmText('')
                      setDeleteError(null)
                      setDeleteOpen(true)
                    }}
                    className="inline-flex items-center gap-2 rounded-xl bg-rose-600 px-4 py-2.5 text-sm font-semibold text-white transition hover:bg-rose-700 focus:outline-none focus-visible:ring-2 focus-visible:ring-rose-500"
                  >
                    <Trash2 className="h-4 w-4" aria-hidden="true" />
                    Delete Account
                  </button>
                </CardContent>
              </Card>
            </>
          )}

          {activeSection === 'appearance' && (
            <Card aria-labelledby="appearance-heading">
              <CardHeader>
                <CardTitle id="appearance-heading">Appearance</CardTitle>
                <CardDescription>
                  Choose how CareerGuard AI looks across Dashboard, Profile, Settings, Resume, and
                  Fake Job Detection pages. Saved to your account.
                </CardDescription>
              </CardHeader>
              <CardContent className="grid gap-3 sm:grid-cols-3">
                {[
                  {
                    value: 'light',
                    label: 'Light Mode',
                    desc: 'Clean high-clarity daylight surface',
                    icon: Sun,
                  },
                  {
                    value: 'dark',
                    label: 'Dark Mode',
                    desc: 'Low-glare slate theme for night work',
                    icon: Moon,
                  },
                  {
                    value: 'system',
                    label: 'System Default',
                    desc: 'Automatically match your OS setting',
                    icon: Monitor,
                  },
                ].map((opt) => {
                  const Icon = opt.icon
                  const currentTheme = settings.theme_preference || themePreference
                  const selected = currentTheme === opt.value
                  return (
                    <button
                      key={opt.value}
                      type="button"
                      aria-pressed={selected}
                      disabled={savingSection === 'appearance'}
                      onClick={() => handleThemeChange(opt.value)}
                      className={`flex flex-col items-start rounded-xl border p-4 text-left transition focus:outline-none focus-visible:ring-2 focus-visible:ring-brand-500 ${
                        selected
                          ? 'border-brand-600 bg-brand-50 text-brand-700 dark:text-blue-200'
                          : 'border-slate-200 bg-white text-slate-700 hover:bg-slate-50'
                      }`}
                    >
                      <Icon className="h-5 w-5" aria-hidden="true" />
                      <span className="mt-3 text-sm font-semibold">{opt.label}</span>
                      <span className="mt-1 text-xs opacity-80">{opt.desc}</span>
                    </button>
                  )
                })}
              </CardContent>
            </Card>
          )}

          {activeSection === 'notifications' && (
            <div className="space-y-6">
              <Card aria-labelledby="notifications-heading">
                <CardHeader className="flex flex-wrap items-start justify-between gap-3">
                  <div>
                    <CardTitle id="notifications-heading">Notification Preferences</CardTitle>
                    <CardDescription>
                      Configure which activity alerts you wish to enable on your account.
                    </CardDescription>
                  </div>
                  <Badge
                    variant={settings.capabilities?.notification_delivery_configured ? 'low' : 'medium'}
                    dot
                  >
                    {settings.capabilities?.notification_delivery_configured
                      ? `Email active (${(settings.capabilities.email_provider || 'smtp').toUpperCase()})`
                      : 'Email provider not configured'}
                  </Badge>
                </CardHeader>
                <CardContent className="space-y-4">
                  {settings.capabilities?.notification_delivery_configured ? (
                    <Alert variant="success">
                      <strong>Email delivery configured:</strong> Notifications enabled below are
                      dispatched asynchronously via{' '}
                      <code>{settings.capabilities.email_provider?.toUpperCase()}</code> with
                      deduplication and confirmed delivery tracking.
                    </Alert>
                  ) : (
                    <Alert variant="warning">
                      <strong>Delivery service not configured:</strong> Your toggle preferences are
                      saved in Supabase, but automated email dispatch requires backend credentials (
                      <code>NOTIFICATION_FROM_EMAIL</code> plus <code>RESEND_API_KEY</code> or{' '}
                      <code>SMTP_*</code>). Push delivery is also disabled until Service Worker and
                      VAPID setup are added.
                    </Alert>
                  )}

                  <div className="divide-y divide-slate-100">
                    <ToggleRow
                      id="notif-email"
                      label="Email Notifications"
                      description="Master opt-in for receiving enabled alerts at your verified account email."
                      checked={settings.notification_preferences.email_notifications}
                      disabled={savingSection === 'notifications'}
                      onChange={(val) => handleNotificationToggle('email_notifications', val)}
                    />
                    <ToggleRow
                      id="notif-security"
                      label="Security Alerts"
                      description="Alerts for password updates and account security events."
                      checked={settings.notification_preferences.security_alerts}
                      disabled={savingSection === 'notifications'}
                      onChange={(val) => handleNotificationToggle('security_alerts', val)}
                    />
                    <ToggleRow
                      id="notif-resume"
                      label="Resume Activity Notifications"
                      description="Updates on resume uploads, skill extraction, and removals."
                      checked={settings.notification_preferences.resume_activity_notifications}
                      disabled={savingSection === 'notifications'}
                      onChange={(val) =>
                        handleNotificationToggle('resume_activity_notifications', val)
                      }
                    />
                    <ToggleRow
                      id="notif-analysis"
                      label="Job Analysis Notifications"
                      description="Alerts when high-risk job or internship patterns are detected."
                      checked={settings.notification_preferences.job_analysis_notifications}
                      disabled={savingSection === 'notifications'}
                      onChange={(val) => handleNotificationToggle('job_analysis_notifications', val)}
                    />
                    <ToggleRow
                      id="notif-product"
                      label="Product Updates"
                      description="Release notes on CareerGuard AI fraud rules and workspace tools."
                      checked={settings.notification_preferences.product_updates}
                      disabled={savingSection === 'notifications'}
                      onChange={(val) => handleNotificationToggle('product_updates', val)}
                    />
                  </div>

                  <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-100 pt-4">
                    <p className="text-xs text-slate-500">
                      Test your backend email queue and inspect confirmed delivery status below.
                    </p>
                    <button
                      type="button"
                      onClick={handleSendTestEmail}
                      disabled={sendingTestEmail}
                      className="inline-flex items-center gap-2 rounded-xl border border-slate-300 bg-white px-3.5 py-2 text-xs font-semibold text-slate-700 transition hover:bg-slate-50 disabled:opacity-60"
                    >
                      {sendingTestEmail ? 'Queueing test email…' : 'Send Test Email'}
                    </button>
                  </div>

                  {testEmailResult && (
                    <Alert
                      variant={
                        testEmailResult.notification?.delivery_status === 'sent'
                          ? 'success'
                          : testEmailResult.notification?.delivery_status === 'failed'
                            ? 'error'
                            : 'info'
                      }
                    >
                      {testEmailResult.status_message}
                    </Alert>
                  )}
                </CardContent>
              </Card>

              <Card aria-labelledby="push-readiness-heading">
                <CardHeader className="flex flex-wrap items-start justify-between gap-3">
                  <div>
                    <CardTitle id="push-readiness-heading">Browser Push Notifications</CardTitle>
                    <CardDescription>
                      Requirements check for Web Push notifications (never shown as active until
                      Service Worker + VAPID keys are configured).
                    </CardDescription>
                  </div>
                  <Badge variant="neutral">Not enabled</Badge>
                </CardHeader>
                <CardContent className="grid gap-3 text-xs sm:grid-cols-3">
                  <div className="rounded-xl border border-slate-200/80 bg-slate-50/70 p-3">
                    <p className="font-semibold text-slate-800">Browser Permission</p>
                    <p className="mt-1 text-slate-600">
                      {typeof window !== 'undefined' && 'Notification' in window
                        ? `API supported (permission: ${window.Notification.permission})`
                        : 'Notification API unavailable'}
                    </p>
                  </div>
                  <div className="rounded-xl border border-slate-200/80 bg-slate-50/70 p-3">
                    <p className="font-semibold text-slate-800">Service Worker</p>
                    <p className="mt-1 text-slate-600">
                      {typeof navigator !== 'undefined' && 'serviceWorker' in navigator
                        ? 'Supported by browser (no worker registered)'
                        : 'Not supported'}
                    </p>
                  </div>
                  <div className="rounded-xl border border-slate-200/80 bg-slate-50/70 p-3">
                    <p className="font-semibold text-slate-800">Push Subscription</p>
                    <p className="mt-1 text-slate-600">
                      Server VAPID keys not configured — push delivery disabled
                    </p>
                  </div>
                </CardContent>
              </Card>

              <Card aria-labelledby="notif-history-heading">
                <CardHeader>
                  <CardTitle id="notif-history-heading">Notification History &amp; Delivery Log</CardTitle>
                  <CardDescription>
                    Recent security, resume, and job-analysis notifications recorded for your account.
                  </CardDescription>
                </CardHeader>
                <CardContent className="space-y-3">
                  {notifHistory && notifHistory.schema_ready === false && (
                    <Alert variant="warning">
                      {notifHistory.note ||
                        'Apply supabase/migrations/20261208000002_notifications.sql to enable notification history.'}
                    </Alert>
                  )}
                  {notifLoading ? (
                    <p className="text-xs text-slate-500">Loading notification history…</p>
                  ) : !notifHistory?.items?.length ? (
                    <p className="text-xs text-slate-500">No notification events recorded yet.</p>
                  ) : (
                    <ul className="divide-y divide-slate-100">
                      {notifHistory.items.map((item) => (
                        <li key={item.id} className="flex flex-wrap items-start justify-between gap-3 py-3 first:pt-0 last:pb-0">
                          <div className="min-w-0 flex-1">
                            <div className="flex flex-wrap items-center gap-2">
                              <p className="text-sm font-medium text-slate-900">{item.title}</p>
                              <Badge
                                variant={
                                  item.delivery_status === 'sent'
                                    ? 'low'
                                    : item.delivery_status === 'failed'
                                      ? 'high'
                                      : 'neutral'
                                }
                              >
                                {item.delivery_status}
                              </Badge>
                              {!item.is_read && <Badge variant="brand">Unread</Badge>}
                            </div>
                            <p className="mt-0.5 text-xs text-slate-600">{item.message}</p>
                            {item.error_message && (
                              <p className="mt-1 text-[11px] text-amber-700">{item.error_message}</p>
                            )}
                          </div>
                          {!item.is_read && (
                            <button
                              type="button"
                              onClick={() => handleMarkRead(item.id)}
                              className="rounded-lg border border-slate-200 px-2.5 py-1 text-xs font-medium text-slate-600 hover:bg-slate-50"
                            >
                              Mark read
                            </button>
                          )}
                        </li>
                      ))}
                    </ul>
                  )}
                </CardContent>
              </Card>
            </div>
          )}

          {activeSection === 'security' && (
            <Card aria-labelledby="security-heading">
              <CardHeader>
                <CardTitle id="security-heading">Privacy &amp; Security</CardTitle>
                <CardDescription>
                  Review your active session details, Row Level Security guarantees, and sensitive
                  account actions.
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-5">
                <dl className="grid gap-4 rounded-xl border border-slate-200/80 bg-slate-50/70 p-4 text-sm sm:grid-cols-2">
                  <div>
                    <dt className="text-xs font-medium uppercase tracking-wide text-slate-400">
                      Authenticated Account
                    </dt>
                    <dd className="mt-1 font-medium text-slate-900">{displayEmail}</dd>
                  </div>
                  <div>
                    <dt className="text-xs font-medium uppercase tracking-wide text-slate-400">
                      Session Token Expires
                    </dt>
                    <dd className="mt-1 font-medium text-slate-900">{sessionExpiry}</dd>
                  </div>
                  <div className="sm:col-span-2">
                    <dt className="text-xs font-medium uppercase tracking-wide text-slate-400">
                      Data Isolation &amp; Access Control
                    </dt>
                    <dd className="mt-1 text-xs leading-relaxed text-slate-600">
                      All API calls verify your Supabase JWT (`Bearer` token), and Supabase Row Level
                      Security (`auth.uid()`) ensures you can only view and update your own profile,
                      settings, analyses, and reports. Service-role keys remain strictly on the
                      backend.
                    </dd>
                  </div>
                </dl>

                <div className="flex flex-wrap gap-3">
                  <button
                    type="button"
                    onClick={() => setActiveSection('account')}
                    className="inline-flex items-center gap-2 rounded-xl border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-700 transition hover:bg-slate-50"
                  >
                    <KeyRound className="h-4 w-4" aria-hidden="true" />
                    Change Password
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      setSignOutError(null)
                      setSignOutConfirmOpen(true)
                    }}
                    disabled={signingOut}
                    className="inline-flex items-center gap-2 rounded-xl border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-700 transition hover:bg-slate-50"
                  >
                    <LogOut className="h-4 w-4" aria-hidden="true" />
                    {signingOut ? 'Signing out…' : 'Sign Out'}
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      setDeleteConfirmText('')
                      setDeleteError(null)
                      setDeleteOpen(true)
                    }}
                    className="inline-flex items-center gap-2 rounded-xl bg-rose-600 px-4 py-2 text-sm font-semibold text-white transition hover:bg-rose-700"
                  >
                    <Trash2 className="h-4 w-4" aria-hidden="true" />
                    Delete Account
                  </button>
                </div>
              </CardContent>
            </Card>
          )}

          {activeSection === 'resume' && (
            <Card aria-labelledby="resume-prefs-heading">
              <CardHeader>
                <CardTitle id="resume-prefs-heading">Resume Preferences</CardTitle>
                <CardDescription>
                  Configure defaults for the Resume section on your Profile page.
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-5">
                {settings.capabilities?.resume_storage_configured ? (
                  <Alert variant="info">
                    Resumes are stored in your private <code>user-resumes</code> storage bucket on
                    your <Link to="/profile" className="font-semibold underline">Profile</Link> page.
                    Private authenticated access is enforced regardless of visibility preference.
                  </Alert>
                ) : (
                  <Alert variant="warning">
                    Cloud resume storage is unavailable on this backend. Preferences still guide
                    local file checks on your Profile page.
                  </Alert>
                )}

                <div className="grid gap-4 sm:grid-cols-2">
                  <div>
                    <label
                      htmlFor="default-resume-format"
                      className="block text-sm font-medium text-slate-700"
                    >
                      Default Resume Format
                    </label>
                    <select
                      id="default-resume-format"
                      value={settings.resume_preferences.default_format}
                      disabled={savingSection === 'resume'}
                      onChange={(e) => handleResumePrefChange({ default_format: e.target.value })}
                      className="mt-1.5 block w-full rounded-xl border border-slate-300 bg-white px-3.5 py-2.5 text-sm text-slate-900 focus:border-brand-600 focus:outline-none focus:ring-2 focus:ring-brand-100"
                    >
                      <option value="pdf">PDF (.pdf)</option>
                      <option value="docx">Word Document (.docx)</option>
                    </select>
                  </div>

                  <div>
                    <label
                      htmlFor="default-resume-visibility"
                      className="block text-sm font-medium text-slate-700"
                    >
                      Default Resume Visibility Preference
                    </label>
                    <select
                      id="default-resume-visibility"
                      value={settings.resume_preferences.default_visibility}
                      disabled={savingSection === 'resume'}
                      onChange={(e) =>
                        handleResumePrefChange({ default_visibility: e.target.value })
                      }
                      className="mt-1.5 block w-full rounded-xl border border-slate-300 bg-white px-3.5 py-2.5 text-sm text-slate-900 focus:border-brand-600 focus:outline-none focus:ring-2 focus:ring-brand-100"
                    >
                      <option value="private">Private (only you)</option>
                      <option value="recruiter_only">
                        Recruiter-ready preference (private storage remains enforced)
                      </option>
                    </select>
                  </div>
                </div>

                <div className="divide-y divide-slate-100 border-t border-slate-100 pt-2">
                  <ToggleRow
                    id="resume-redaction"
                    label="Show Sensitive-Info Redaction Reminder"
                    description="Remind you not to leave Aadhaar, PAN, or bank details in uploaded resumes."
                    checked={settings.resume_preferences.include_redaction_reminders}
                    disabled={savingSection === 'resume'}
                    onChange={(val) =>
                      handleResumePrefChange({ include_redaction_reminders: val })
                    }
                  />
                  <ToggleRow
                    id="resume-missing-sections"
                    label="Highlight Missing Profile Sections Before Resume Export"
                    description="Surface incomplete profile areas when reviewing your resume readiness."
                    checked={settings.resume_preferences.highlight_missing_sections}
                    disabled={savingSection === 'resume'}
                    onChange={(val) =>
                      handleResumePrefChange({ highlight_missing_sections: val })
                    }
                  />
                </div>
              </CardContent>
            </Card>
          )}

          {activeSection === 'detection' && (
            <Card aria-labelledby="detection-prefs-heading">
              <CardHeader>
                <CardTitle id="detection-prefs-heading">Job Detection Preferences</CardTitle>
                <CardDescription>
                  Customize how Fake Job Detection displays results and handles history. Underlying ML
                  and rule-engine thresholds remain untouched.
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-5">
                <div>
                  <label
                    htmlFor="default-risk-display"
                    className="block text-sm font-medium text-slate-700"
                  >
                    Default Risk Display Preference
                  </label>
                  <select
                    id="default-risk-display"
                    value={settings.job_detection_preferences.default_risk_display}
                    disabled={savingSection === 'detection'}
                    onChange={(e) =>
                      handleDetectionPrefChange({ default_risk_display: e.target.value })
                    }
                    className="mt-1.5 block w-full rounded-xl border border-slate-300 bg-white px-3.5 py-2.5 text-sm text-slate-900 focus:border-brand-600 focus:outline-none focus:ring-2 focus:ring-brand-100 sm:max-w-xs"
                  >
                    <option value="detailed">Detailed breakdown (ML score, flags &amp; explanation)</option>
                    <option value="compact">Compact summary view (quick verdict first)</option>
                  </select>
                </div>

                <div className="divide-y divide-slate-100 border-t border-slate-100 pt-2">
                  <ToggleRow
                    id="detection-save-history"
                    label="Save Analysis History Automatically"
                    description="When enabled, submitted job checks are stored in your Supabase Analysis History."
                    checked={settings.job_detection_preferences.auto_save_history}
                    disabled={savingSection === 'detection'}
                    onChange={(val) => handleDetectionPrefChange({ auto_save_history: val })}
                  />
                  <ToggleRow
                    id="detection-notifications"
                    label="Job Analysis Notifications"
                    description={
                      settings.capabilities?.notification_delivery_configured
                        ? 'Notify me when an analysis detects high risk.'
                        : 'Saved to your account (automated delivery not configured on this server).'
                    }
                    checked={settings.job_detection_preferences.job_analysis_notifications}
                    disabled={savingSection === 'detection'}
                    onChange={(val) =>
                      handleDetectionPrefChange({ job_analysis_notifications: val })
                    }
                  />
                </div>
              </CardContent>
            </Card>
          )}

          {activeSection === 'support' && (
            <Card aria-labelledby="support-heading">
              <CardHeader>
                <CardTitle id="support-heading">Help &amp; Support</CardTitle>
                <CardDescription>
                  Application information, guidance resources, and data handling practices.
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-5 text-sm text-slate-600">
                <div>
                  <h3 className="font-semibold text-slate-900">About CareerGuard AI</h3>
                  <p className="mt-1 leading-relaxed">
                    CareerGuard AI helps students and job seekers screen job and internship listings
                    using a Linear SVM + TF-IDF text classifier paired with deterministic red-flag
                    heuristics. Assessments are decision-support signals rather than proof of
                    authenticity or fraud.
                  </p>
                </div>

                <div>
                  <h3 className="font-semibold text-slate-900">Help &amp; Support</h3>
                  <p className="mt-1 leading-relaxed">
                    Use the built-in <strong>Help Assistant</strong> button in the bottom-right corner
                    of the workspace for step-by-step navigation, risk-level guidance, and reporting
                    workflows, or visit <Link to="/career" className="text-brand-600 hover:underline">Career Guide</Link>.
                  </p>
                </div>

                <div className="grid gap-4 sm:grid-cols-2">
                  <div className="rounded-xl border border-slate-200/80 bg-slate-50/70 p-4">
                    <h4 className="font-semibold text-slate-900">Privacy Policy Summary</h4>
                    <p className="mt-1 text-xs leading-relaxed">
                      Profile, settings, analyses, and reports are scoped to your authenticated user
                      ID. Account passwords are managed exclusively by Supabase Authentication and are
                      never stored in application tables.
                    </p>
                  </div>
                  <div className="rounded-xl border border-slate-200/80 bg-slate-50/70 p-4">
                    <h4 className="font-semibold text-slate-900">Terms of Use Summary</h4>
                    <p className="mt-1 text-xs leading-relaxed">
                      Always independently verify recruiters, company domains, and offers before
                      sharing personal documents (such as Aadhaar, PAN, or OTPs) or making any
                      payment.
                    </p>
                  </div>
                </div>

                <div className="flex items-center justify-between border-t border-slate-100 pt-4 text-xs text-slate-500">
                  <span>Application Version</span>
                  <span className="font-mono font-semibold text-slate-900">v1.0.0</span>
                </div>
              </CardContent>
            </Card>
          )}
        </div>
      </div>

      <ConfirmDialog
        open={signOutConfirmOpen}
        onClose={() => {
          setSignOutError(null)
          setSignOutConfirmOpen(false)
        }}
        onConfirm={handleSignOut}
        title="Are you sure you want to log out?"
        description="You will need to sign in again to access your CareerGuard AI account."
        confirmLabel="Log Out"
        busyLabel="Signing out…"
        busy={signingOut}
        error={signOutError}
      />

      {/* Explicit Account Deletion Confirmation Modal */}
      <Modal
        open={deleteOpen}
        onClose={() => !deletingAccount && setDeleteOpen(false)}
        title="Delete your account?"
        description="This permanently deletes your account, profile, analyses, red flags, feedback, and reports. This cannot be undone."
      >
        <form onSubmit={handleDeleteAccountConfirm} className="space-y-4">
          {deleteError && <Alert variant="error">{deleteError}</Alert>}
          <FormField
            label="Type DELETE to confirm"
            name="delete_confirmation"
            placeholder="DELETE"
            value={deleteConfirmText}
            onChange={(e) => {
              setDeleteConfirmText(e.target.value)
              setDeleteError(null)
            }}
            disabled={deletingAccount}
          />
          <div className="flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
            <button
              type="button"
              onClick={() => setDeleteOpen(false)}
              disabled={deletingAccount}
              className="rounded-xl border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-60"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={deletingAccount || deleteConfirmText.trim() !== 'DELETE'}
              className="rounded-xl bg-rose-600 px-4 py-2 text-sm font-semibold text-white hover:bg-rose-700 disabled:cursor-not-allowed disabled:opacity-60"
            >
              {deletingAccount ? 'Deleting account…' : 'Permanently Delete Account'}
            </button>
          </div>
        </form>
      </Modal>
    </div>
  )
}
