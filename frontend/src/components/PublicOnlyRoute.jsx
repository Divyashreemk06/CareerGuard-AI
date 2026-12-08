import { Navigate, Outlet, useLocation } from 'react-router-dom'
import { useAuth } from '../hooks/useAuth'
import FullPageSpinner from './FullPageSpinner'

// Wrap routes such as /login and /register: signed-in users are sent on to the page they
// originally asked for, or to /dashboard (the user landing page, PROJECT_SPEC.md §10).
export default function PublicOnlyRoute() {
  const { user, loading } = useAuth()
  const location = useLocation()

  if (loading) return <FullPageSpinner />
  if (user) {
    const from = location.state?.from
    const target = from
      ? { pathname: from.pathname, search: from.search, hash: from.hash }
      : '/dashboard'
    return <Navigate to={target} replace />
  }
  return <Outlet />
}
