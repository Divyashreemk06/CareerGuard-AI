import { useState } from 'react'
import { Link } from 'react-router-dom'
import Alert from '../components/Alert'
import AuthLayout from '../components/AuthLayout'
import FormField from '../components/FormField'
import ResendVerification from '../components/ResendVerification'
import SubmitButton from '../components/SubmitButton'
import { useAuth } from '../hooks/useAuth'
import { updateProfile } from '../services/profile'
import { getAuthErrorMessage } from '../utils/authErrors'
import {
  PASSWORD_MIN_LENGTH,
  hasErrors,
  validateConfirmPassword,
  validateEmail,
  validateFullName,
  validateNewPassword,
} from '../utils/validation'

export default function RegisterPage() {
  const { signUp } = useAuth()

  const [fullName, setFullName] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [errors, setErrors] = useState({})
  const [formError, setFormError] = useState(null)
  const [submitting, setSubmitting] = useState(false)
  // Set when Supabase requires email confirmation before the first sign-in.
  const [pendingEmail, setPendingEmail] = useState(null)

  function clearFieldError(field) {
    setErrors((prev) => (prev[field] ? { ...prev, [field]: null } : prev))
  }

  async function handleSubmit(event) {
    event.preventDefault()
    const nextErrors = {
      fullName: validateFullName(fullName, { required: true }),
      email: validateEmail(email),
      password: validateNewPassword(password),
      confirmPassword: validateConfirmPassword(password, confirmPassword),
    }
    setErrors(nextErrors)
    if (hasErrors(nextErrors)) return

    setFormError(null)
    setSubmitting(true)
    const cleanEmail = email.trim()
    const cleanFullName = fullName.trim()

    const { data, error } = await signUp(cleanEmail, password, {
      full_name: cleanFullName,
    })

    if (error) {
      setSubmitting(false)
      setFormError(getAuthErrorMessage(error))
      return
    }

    if (data?.user && data.user.identities?.length === 0) {
      setSubmitting(false)
      // With confirmation on, Supabase hides whether an address is already registered
      // by returning a user with no identities instead of an error.
      setFormError(
        'This email cannot be registered. If you already have an account, sign in or reset your password.',
      )
      return
    }

    if (data?.session) {
      // Email confirmation is turned off in Supabase: persist full_name immediately,
      // and <PublicOnlyRoute> redirects to /dashboard.
      try {
        await updateProfile({ full_name: cleanFullName })
      } catch {
        // Non-blocking: handle_new_user() trigger + UserDataContext handle sync cleanly.
      } finally {
        setSubmitting(false)
      }
      return
    }

    setSubmitting(false)
    setPendingEmail(cleanEmail)
  }

  if (pendingEmail) {
    return (
      <AuthLayout
        title="Check your email"
        subtitle="One more step to activate your account."
        footer={
          <Link to="/login" className="font-medium text-brand-600 hover:text-brand-700">
            Back to sign in
          </Link>
        }
      >
        <div className="space-y-4">
          <Alert variant="success">
            We sent a verification link to <strong>{pendingEmail}</strong>. Open it to verify your
            address; you will then be signed in.
          </Alert>
          <ResendVerification email={pendingEmail} />
        </div>
      </AuthLayout>
    )
  }

  return (
    <AuthLayout
      title="Create your account"
      subtitle="Check job and internship postings before you apply."
      footer={
        <>
          Already have an account?{' '}
          <Link to="/login" className="font-medium text-brand-600 hover:text-brand-700">
            Sign in
          </Link>
        </>
      }
    >
      <form onSubmit={handleSubmit} noValidate className="space-y-4">
        {formError && <Alert variant="error">{formError}</Alert>}

        <FormField
          label="Full name"
          name="fullName"
          autoComplete="name"
          placeholder="e.g., Asha Rao"
          value={fullName}
          onChange={(e) => {
            setFullName(e.target.value)
            clearFieldError('fullName')
          }}
          error={errors.fullName}
          disabled={submitting}
        />
        <FormField
          label="Email"
          type="email"
          name="email"
          autoComplete="email"
          placeholder="you@example.edu"
          value={email}
          onChange={(e) => {
            setEmail(e.target.value)
            clearFieldError('email')
          }}
          error={errors.email}
          disabled={submitting}
        />
        <FormField
          label="Password"
          type="password"
          name="password"
          autoComplete="new-password"
          value={password}
          onChange={(e) => {
            setPassword(e.target.value)
            clearFieldError('password')
          }}
          error={errors.password}
          hint={`At least ${PASSWORD_MIN_LENGTH} characters, with a letter and a number.`}
          disabled={submitting}
        />
        <FormField
          label="Confirm password"
          type="password"
          name="confirmPassword"
          autoComplete="new-password"
          value={confirmPassword}
          onChange={(e) => {
            setConfirmPassword(e.target.value)
            clearFieldError('confirmPassword')
          }}
          error={errors.confirmPassword}
          disabled={submitting}
        />

        <SubmitButton loading={submitting} loadingLabel="Creating account…">
          Create account
        </SubmitButton>
      </form>
    </AuthLayout>
  )
}
