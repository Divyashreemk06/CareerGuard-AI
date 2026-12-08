import { useEffect, useState } from 'react'
import { useAuth } from '../hooks/useAuth'
import { getAuthErrorMessage } from '../utils/authErrors'
import Alert from './Alert'
import Spinner from './Spinner'

const COOLDOWN_SECONDS = 60 // Supabase limits how often emails can be sent

// "Resend verification email" button with a cooldown and its own status message.
export default function ResendVerification({ email }) {
  const { resendVerification } = useAuth()
  const [sending, setSending] = useState(false)
  const [cooldown, setCooldown] = useState(0)
  const [status, setStatus] = useState(null) // { variant, text }

  useEffect(() => {
    if (cooldown <= 0) return undefined
    const timer = setTimeout(() => setCooldown((c) => c - 1), 1000)
    return () => clearTimeout(timer)
  }, [cooldown])

  async function handleResend() {
    setSending(true)
    setStatus(null)
    const { error } = await resendVerification(email)
    setSending(false)
    setCooldown(COOLDOWN_SECONDS)
    setStatus(
      error
        ? { variant: 'error', text: getAuthErrorMessage(error) }
        : { variant: 'success', text: 'Verification email sent. Check your inbox and spam folder.' },
    )
  }

  return (
    <div className="space-y-3">
      {status && <Alert variant={status.variant}>{status.text}</Alert>}
      <button
        type="button"
        onClick={handleResend}
        disabled={sending || cooldown > 0}
        className="flex w-full items-center justify-center gap-2 rounded-lg border border-gray-300 bg-white px-4 py-2.5 text-sm font-medium text-gray-700 hover:bg-gray-50 focus:outline-none focus:ring-2 focus:ring-brand-500 focus:ring-offset-2 disabled:cursor-not-allowed disabled:opacity-60"
      >
        {sending && <Spinner className="h-4 w-4" />}
        {sending
          ? 'Sending…'
          : cooldown > 0
            ? `Resend available in ${cooldown}s`
            : 'Resend verification email'}
      </button>
    </div>
  )
}
