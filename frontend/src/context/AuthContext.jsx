import { createContext, useCallback, useEffect, useMemo, useState } from 'react'
import { supabase, isSupabaseConfigured } from '../services/supabase'

export const AuthContext = createContext(null)

const CONFIG_ERROR = {
  message:
    'Supabase is not configured. Set VITE_SUPABASE_URL and VITE_SUPABASE_ANON_KEY in frontend/.env.local.',
}

// Read once, when this module loads, BEFORE the Supabase client removes the link
// parameters from the URL. Email links (verification, password reset) land on the
// app with these parameters in the URL hash or query string.
function readUrlParams() {
  if (typeof window === 'undefined') return new URLSearchParams()
  const params = new URLSearchParams(window.location.search)
  new URLSearchParams(window.location.hash.replace(/^#/, '')).forEach((value, key) => {
    params.set(key, value)
  })
  return params
}
const initialUrlParams = readUrlParams()
const startedFromRecoveryLink = initialUrlParams.get('type') === 'recovery'
const initialLinkError = initialUrlParams.get('error_description')
  ? 'This link is invalid or has expired. Please request a new one.'
  : null

const redirectUrl = (path) => `${window.location.origin}${path}`

export function AuthProvider({ children }) {
  const [session, setSession] = useState(null)
  const [loading, setLoading] = useState(isSupabaseConfigured)
  // True while the user arrived through a password-reset link and must choose a new password.
  const [isRecovery, setIsRecovery] = useState(startedFromRecoveryLink)
  // Set when a verification / reset link in the URL was rejected (expired, already used).
  const [linkError, setLinkError] = useState(initialLinkError)

  useEffect(() => {
    if (!supabase) return undefined

    // Keeps the session in sync: sign-in, sign-out, token refresh and other tabs.
    // Do not await other Supabase calls inside this callback (can deadlock the client).
    const {
      data: { subscription },
    } = supabase.auth.onAuthStateChange((event, nextSession) => {
      setSession(nextSession)
      if (event === 'PASSWORD_RECOVERY') setIsRecovery(true)
      if (event === 'SIGNED_OUT') setIsRecovery(false)
      if (event === 'INITIAL_SESSION') setLoading(false)
    })

    // Restores the session saved in localStorage after a page refresh.
    supabase.auth.getSession().then(({ data }) => {
      setSession(data.session)
      setLoading(false)
    })

    return () => subscription.unsubscribe()
  }, [])

  // Remove the error parameters from the address bar once they have been captured.
  useEffect(() => {
    if (initialLinkError) {
      window.history.replaceState(null, '', window.location.pathname)
    }
  }, [])

  const clearLinkError = useCallback(() => setLinkError(null), [])

  const signUp = useCallback(async (email, password, profileMetadata = {}) => {
    if (!supabase) return { data: null, error: CONFIG_ERROR }
    const cleanMetadata =
      profileMetadata && typeof profileMetadata === 'object' ? profileMetadata : {}
    return supabase.auth.signUp({
      email,
      password,
      options: {
        emailRedirectTo: redirectUrl('/login'),
        data: cleanMetadata,
      },
    })
  }, [])

  const signIn = useCallback(async (email, password) => {
    if (!supabase) return { data: null, error: CONFIG_ERROR }
    return supabase.auth.signInWithPassword({ email, password })
  }, [])

  const signOut = useCallback(async () => {
    if (!supabase) return { error: null }
    return supabase.auth.signOut({ scope: 'local' })
  }, [])

  const requestPasswordReset = useCallback(async (email) => {
    if (!supabase) return { data: null, error: CONFIG_ERROR }
    return supabase.auth.resetPasswordForEmail(email, {
      redirectTo: redirectUrl('/reset-password'),
    })
  }, [])

  const updatePassword = useCallback(async (password) => {
    if (!supabase) return { data: null, error: CONFIG_ERROR }
    return supabase.auth.updateUser({ password })
  }, [])

  const reauthenticateAndUpdatePassword = useCallback(
    async (currentPassword, newPassword) => {
      if (!supabase) return { data: null, error: CONFIG_ERROR }
      const email = session?.user?.email
      if (!email) {
        return { data: null, error: { message: 'No active authenticated session found.' } }
      }
      const { error: verifyError } = await supabase.auth.signInWithPassword({
        email,
        password: currentPassword,
      })
      if (verifyError) {
        return {
          data: null,
          error: { message: 'Current password is incorrect.' },
        }
      }
      return supabase.auth.updateUser({ password: newPassword })
    },
    [session?.user?.email],
  )

  const resendVerification = useCallback(async (email) => {
    if (!supabase) return { data: null, error: CONFIG_ERROR }
    return supabase.auth.resend({
      type: 'signup',
      email,
      options: { emailRedirectTo: redirectUrl('/login') },
    })
  }, [])

  const value = useMemo(
    () => ({
      session,
      user: session?.user ?? null,
      loading,
      isRecovery,
      linkError,
      configured: isSupabaseConfigured,
      clearLinkError,
      signUp,
      signIn,
      signOut,
      requestPasswordReset,
      updatePassword,
      reauthenticateAndUpdatePassword,
      resendVerification,
    }),
    [
      session,
      loading,
      isRecovery,
      linkError,
      clearLinkError,
      signUp,
      signIn,
      signOut,
      requestPasswordReset,
      updatePassword,
      reauthenticateAndUpdatePassword,
      resendVerification,
    ],
  )

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}
