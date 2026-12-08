import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import Alert from '../components/Alert'
import AuthLayout from '../components/AuthLayout'
import FormField from '../components/FormField'
import FullPageSpinner from '../components/FullPageSpinner'
import SubmitButton from '../components/SubmitButton'
import { useAuth } from '../hooks/useAuth'
import { getAuthErrorMessage } from '../utils/authErrors'
import {
  PASSWORD_MIN_LENGTH,
  hasErrors,
  validateConfirmPassword,
  validateEmail,
  validateNewPassword,
} from '../utils/validation'

const backToLogin = (
  <Link to="/login" className="font-medium text-brand-600 hover:text-brand-700">
    Back to sign in
  </Link>
)

// Step 1: ask for an email address and send the reset link.
function RequestResetForm() {
  const { requestPasswordReset, linkError, clearLinkError } = useAuth()
  const [email, setEmail] = useState('')
  const [error, setError] = useState(null)
  const [formError, setFormError] = useState(null)
  const [submitting, setSubmitting] = useState(false)
  const [sentTo, setSentTo] = useState(null)

  async function handleSubmit(event) {
    event.preventDefault()
    const emailError = validateEmail(email)
    setError(emailError)
    if (emailError) return

    clearLinkError()
    setFormError(null)
    setSubmitting(true)
    const cleanEmail = email.trim()
    const { error: resetError } = await requestPasswordReset(cleanEmail)
    setSubmitting(false)

    if (resetError) {
      setFormError(getAuthErrorMessage(resetError))
      return
    }
    setSentTo(cleanEmail)
  }

  if (sentTo) {
    return (
      <AuthLayout title="Check your email" footer={backToLogin}>
        <div className="space-y-4">
          <Alert variant="success">
            If an account exists for <strong>{sentTo}</strong>, a password reset link is on its way.
            Check your inbox and spam folder.
          </Alert>
          <button
            type="button"
            onClick={() => setSentTo(null)}
            className="text-sm font-medium text-brand-600 hover:text-brand-700"
          >
            Use a different email
          </button>
        </div>
      </AuthLayout>
    )
  }

  return (
    <AuthLayout
      title="Forgot your password?"
      subtitle="Enter your email and we will send you a link to reset it."
      footer={backToLogin}
    >
      <form onSubmit={handleSubmit} noValidate className="space-y-4">
        {linkError && <Alert variant="error">{linkError}</Alert>}
        {formError && <Alert variant="error">{formError}</Alert>}

        <FormField
          label="Email"
          type="email"
          name="email"
          autoComplete="email"
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          error={error}
          disabled={submitting}
        />

        <SubmitButton loading={submitting} loadingLabel="Sending link…">
          Send reset link
        </SubmitButton>
      </form>
    </AuthLayout>
  )
}

// Step 2: the user followed the emailed link and now has a recovery session.
function UpdatePasswordForm() {
  const navigate = useNavigate()
  const { updatePassword, signOut } = useAuth()
  const [password, setPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [errors, setErrors] = useState({})
  const [formError, setFormError] = useState(null)
  const [submitting, setSubmitting] = useState(false)

  async function handleSubmit(event) {
    event.preventDefault()
    const nextErrors = {
      password: validateNewPassword(password),
      confirmPassword: validateConfirmPassword(password, confirmPassword),
    }
    setErrors(nextErrors)
    if (hasErrors(nextErrors)) return

    setFormError(null)
    setSubmitting(true)
    const { error } = await updatePassword(password)
    if (error) {
      setFormError(getAuthErrorMessage(error))
      setSubmitting(false)
      return
    }

    // End the temporary recovery session and ask the user to sign in with the new password.
    await signOut()
    navigate('/login', {
      replace: true,
      state: { notice: 'Password updated. Please sign in with your new password.' },
    })
  }

  return (
    <AuthLayout title="Choose a new password" subtitle="Enter a new password for your account.">
      <form onSubmit={handleSubmit} noValidate className="space-y-4">
        {formError && <Alert variant="error">{formError}</Alert>}

        <FormField
          label="New password"
          type="password"
          name="password"
          autoComplete="new-password"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          error={errors.password}
          hint={`At least ${PASSWORD_MIN_LENGTH} characters, with a letter and a number.`}
          disabled={submitting}
        />
        <FormField
          label="Confirm new password"
          type="password"
          name="confirmPassword"
          autoComplete="new-password"
          value={confirmPassword}
          onChange={(e) => setConfirmPassword(e.target.value)}
          error={errors.confirmPassword}
          disabled={submitting}
        />

        <SubmitButton loading={submitting} loadingLabel="Updating password…">
          Update password
        </SubmitButton>
      </form>
    </AuthLayout>
  )
}

// /reset-password serves both steps (PROJECT_SPEC.md §10 lists a single route).
export default function ResetPasswordPage() {
  const { user, loading, isRecovery } = useAuth()

  if (loading) return <FullPageSpinner />
  return isRecovery && user ? <UpdatePasswordForm /> : <RequestResetForm />
}
