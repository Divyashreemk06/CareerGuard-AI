// Turns Supabase Auth errors into short, user-friendly messages.

const RATE_LIMIT_MESSAGE = 'Too many attempts. Please wait a few minutes and try again.'

export function getAuthErrorMessage(error) {
  if (!error) return 'Something went wrong. Please try again.'

  switch (error.code) {
    case 'invalid_credentials':
      return 'Incorrect email or password.'
    case 'email_not_confirmed':
      return 'Please verify your email address before signing in.'
    case 'user_already_exists':
    case 'email_exists':
      return 'An account with this email already exists. Try signing in instead.'
    case 'weak_password':
      return error.message || 'That password is too weak. Choose a stronger one.'
    case 'same_password':
      return 'Your new password must be different from your current one.'
    case 'signup_disabled':
      return 'Sign-ups are currently disabled.'
    case 'over_request_rate_limit':
    case 'over_email_send_rate_limit':
      return RATE_LIMIT_MESSAGE
    default:
      break
  }

  if (error.name === 'AuthSessionMissingError') {
    return 'This reset link has expired or was already used. Please request a new one.'
  }
  if (error.status === 429) return RATE_LIMIT_MESSAGE
  if (/invalid api key/i.test(error.message ?? '')) {
    return 'Authentication configuration error: Supabase rejected VITE_SUPABASE_ANON_KEY. Check the Publishable / anon key in Supabase Dashboard → Project Settings → API Keys, update frontend/.env.local, and restart Vite.'
  }
  if (
    error.name === 'AuthRetryableFetchError' ||
    /failed to fetch|network/i.test(error.message ?? '')
  ) {
    return 'Could not reach the authentication server. Check your connection and try again.'
  }
  return error.message || 'Something went wrong. Please try again.'
}
