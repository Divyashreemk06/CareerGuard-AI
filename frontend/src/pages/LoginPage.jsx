import { useState } from 'react'
import { Link, useLocation } from 'react-router-dom'
import Alert from '../components/Alert'
import AuthLayout from '../components/AuthLayout'
import FormField from '../components/FormField'
import ResendVerification from '../components/ResendVerification'
import SubmitButton from '../components/SubmitButton'
import { useAuth } from '../hooks/useAuth'
import { getAuthErrorMessage } from '../utils/authErrors'
import { hasErrors, validateEmail, validateLoginPassword } from '../utils/validation'

export default function LoginPage() {
  const location = useLocation()
  const { signIn, linkError, clearLinkError } = useAuth()

  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [errors, setErrors] = useState({})
  const [formError, setFormError] = useState(null)
  const [needsVerification, setNeedsVerification] = useState(false)
  const [submitting, setSubmitting] = useState(false)

  // Message passed by other pages, e.g. after a successful password reset.
  const notice = location.state?.notice

  async function handleSubmit(event) {
    event.preventDefault()
    const nextErrors = { email: validateEmail(email), password: validateLoginPassword(password) }
    setErrors(nextErrors)
    if (hasErrors(nextErrors)) return

    clearLinkError()
    setFormError(null)
    setNeedsVerification(false)
    setSubmitting(true)

    const { error } = await signIn(email.trim(), password)
    if (error) {
      setFormError(getAuthErrorMessage(error))
      setNeedsVerification(error.code === 'email_not_confirmed')
    }
    // On success the auth state changes and <PublicOnlyRoute> redirects away from this page.
    setSubmitting(false)
  }

  return (
    <AuthLayout
      title="Welcome back"
      subtitle="Sign in to check job and internship postings."
      footer={
        <>
          New to CareerGuard AI?{' '}
          <Link to="/register" className="font-medium text-brand-600 hover:text-brand-700">
            Create an account
          </Link>
        </>
      }
    >
      <form onSubmit={handleSubmit} noValidate className="space-y-4">
        {notice && <Alert variant="success">{notice}</Alert>}
        {linkError && <Alert variant="error">{linkError}</Alert>}
        {formError && <Alert variant="error">{formError}</Alert>}

        <FormField
          label="Email"
          type="email"
          name="email"
          autoComplete="email"
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          error={errors.email}
          disabled={submitting}
        />
        <div>
          <FormField
            label="Password"
            type="password"
            name="password"
            autoComplete="current-password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            error={errors.password}
            disabled={submitting}
          />
          <div className="mt-2 text-right">
            <Link
              to="/reset-password"
              className="text-sm font-medium text-brand-600 hover:text-brand-700"
            >
              Forgot password?
            </Link>
          </div>
        </div>

        <SubmitButton loading={submitting} loadingLabel="Signing in…">
          Sign in
        </SubmitButton>
      </form>

      {needsVerification && (
        <div className="mt-4">
          <ResendVerification email={email.trim()} />
        </div>
      )}
    </AuthLayout>
  )
}
