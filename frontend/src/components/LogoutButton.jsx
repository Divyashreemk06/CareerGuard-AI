import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useAuth } from '../hooks/useAuth'
import { getAuthErrorMessage } from '../utils/authErrors'
import Spinner from './Spinner'
import { ConfirmDialog } from './ui'

// Reusable sign-out button with consistent confirmation dialog.
export default function LogoutButton({ className = '' }) {
  const { signOut } = useAuth()
  const navigate = useNavigate()
  const [confirmOpen, setConfirmOpen] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)

  async function handleLogout() {
    setBusy(true)
    setError(null)
    const { error: signOutError } = await signOut()
    if (signOutError) {
      setError(getAuthErrorMessage(signOutError))
      setBusy(false)
      return
    }
    setConfirmOpen(false)
    navigate('/login', { replace: true })
  }

  return (
    <div className={className}>
      <button
        type="button"
        onClick={() => {
          setError(null)
          setConfirmOpen(true)
        }}
        disabled={busy}
        className="inline-flex items-center gap-2 rounded-lg border border-gray-300 bg-white px-4 py-2 text-sm font-medium text-gray-700 hover:bg-gray-50 focus:outline-none focus:ring-2 focus:ring-brand-500 focus:ring-offset-2 disabled:cursor-not-allowed disabled:opacity-60"
      >
        {busy && <Spinner className="h-4 w-4" />}
        {busy ? 'Signing out…' : 'Log out'}
      </button>
      {error && (
        <p role="alert" className="mt-2 text-sm text-red-600">
          {error}
        </p>
      )}

      <ConfirmDialog
        open={confirmOpen}
        onClose={() => {
          setError(null)
          setConfirmOpen(false)
        }}
        onConfirm={handleLogout}
        title="Are you sure you want to log out?"
        description="You will be signed out of your CareerGuard AI session."
        confirmLabel="Log Out"
        busyLabel="Signing out…"
        busy={busy}
        error={error}
      />
    </div>
  )
}
