import { useEffect, useState } from 'react'
import {
  Compass,
  FileText,
  History,
  LayoutDashboard,
  LogOut,
  Menu,
  PanelLeftClose,
  PanelLeftOpen,
  Plus,
  ScanSearch,
  Settings,
  User,
  X,
} from 'lucide-react'
import { Link, NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom'
import { useAuth } from '../hooks/useAuth'
import { useOptionalUserData } from '../context/UserDataContext'
import { getProfile } from '../services/profile'
import { getAuthErrorMessage } from '../utils/authErrors'
import HelpChatbot from './HelpChatbot'
import Spinner from './Spinner'
import VoiceAssistant from './VoiceAssistant'
import { Badge, ConfirmDialog, ShieldLogo } from './ui'

// Routes follow PROJECT_SPEC.md §10 plus Career Guide workspace view.
const NAV_ITEMS = [
  { label: 'Dashboard', to: '/dashboard', icon: LayoutDashboard, end: true },
  { label: 'Analyse Job', to: '/analyze', icon: ScanSearch },
  { label: 'Analysis History', to: '/analyses', icon: History },
  { label: 'Reports', to: '/reports', icon: FileText },
  { label: 'Career Guide', to: '/career', icon: Compass },
  { label: 'Profile', to: '/profile', icon: User },
  { label: 'Settings', to: '/settings', icon: Settings },
]

const PAGE_TITLES = [
  { prefix: '/dashboard', title: 'Dashboard' },
  { prefix: '/analyze', title: 'Analyse Job' },
  { prefix: '/analyses/', title: 'Analysis Details' },
  { prefix: '/analyses', title: 'Analysis History' },
  { prefix: '/reports', title: 'Reports' },
  { prefix: '/career', title: 'Career Guide' },
  { prefix: '/profile', title: 'Your Profile' },
  { prefix: '/settings', title: 'Settings' },
]

function getPageTitle(pathname) {
  return PAGE_TITLES.find((entry) => pathname.startsWith(entry.prefix))?.title ?? 'CareerGuard AI'
}

function getInitials(fullName, email) {
  const source = (fullName || '').trim()
  if (source) {
    const parts = source.split(/\s+/).filter(Boolean)
    return parts
      .slice(0, 2)
      .map((part) => part[0].toUpperCase())
      .join('')
  }
  return (email?.[0] ?? 'U').toUpperCase()
}

export default function DashboardLayout() {
  const { user, signOut } = useAuth()
  const userData = useOptionalUserData()
  const navigate = useNavigate()
  const location = useLocation()

  const [menuOpen, setMenuOpen] = useState(false)
  const [collapsed, setCollapsed] = useState(() => {
    try {
      return window.localStorage.getItem('cg_sidebar_collapsed') === 'true'
    } catch {
      return false
    }
  })
  const [localProfile, setLocalProfile] = useState(null)
  const [logoutConfirmOpen, setLogoutConfirmOpen] = useState(false)
  const [loggingOut, setLoggingOut] = useState(false)
  const [logoutError, setLogoutError] = useState(null)

  const profile = userData ? userData.profile : localProfile

  const closeMenu = () => setMenuOpen(false)

  const toggleCollapsed = () => {
    setCollapsed((prev) => {
      const next = !prev
      try {
        window.localStorage.setItem('cg_sidebar_collapsed', String(next))
      } catch {
        // Ignore storage restrictions
      }
      return next
    })
  }

  // Fallback fetch only when rendered outside UserDataProvider.
  useEffect(() => {
    if (userData) return undefined
    let cancelled = false
    getProfile()
      .then((data) => {
        if (!cancelled) setLocalProfile(data)
      })
      .catch(() => {
        // Non-blocking: falls back to Supabase session email.
      })
    return () => {
      cancelled = true
    }
  }, [userData, location.pathname])

  // Mobile drawer: close with Escape and stop the page behind it from scrolling.
  useEffect(() => {
    if (!menuOpen) return undefined
    const onKeyDown = (event) => {
      if (event.key === 'Escape') setMenuOpen(false)
    }
    document.addEventListener('keydown', onKeyDown)
    const previousOverflow = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    return () => {
      document.removeEventListener('keydown', onKeyDown)
      document.body.style.overflow = previousOverflow
    }
  }, [menuOpen])

  async function handleLogout() {
    setLoggingOut(true)
    setLogoutError(null)
    const { error } = await signOut()
    if (error) {
      setLogoutError(getAuthErrorMessage(error))
      setLoggingOut(false)
      return
    }
    setLogoutConfirmOpen(false)
    navigate('/login', { replace: true })
  }

  const displayName = profile?.full_name?.trim() || user?.email?.split('@')[0] || 'Account'
  const displayEmail = profile?.email || user?.email || ''
  const initials = getInitials(profile?.full_name, displayEmail)
  const pageTitle = getPageTitle(location.pathname)

  return (
    <div className="min-h-screen bg-canvas lg:flex">
      {menuOpen && (
        <div
          className="fixed inset-0 z-30 bg-navy-950/50 backdrop-blur-[1px] lg:hidden"
          onClick={closeMenu}
          aria-hidden="true"
        />
      )}

      <aside
        id="app-sidebar"
        aria-label="Sidebar"
        className={`fixed inset-y-0 left-0 z-40 flex flex-col border-r border-slate-200/90 bg-white transition-all duration-200 lg:sticky lg:top-0 lg:h-screen lg:shrink-0 lg:translate-x-0 lg:visible ${
          collapsed ? 'w-64 lg:w-[4.75rem]' : 'w-64'
        } ${menuOpen ? 'translate-x-0' : 'invisible -translate-x-full'}`}
      >
        {/* Brand header */}
        <div
          className={`flex h-16 items-center border-b border-slate-200/80 px-4 ${
            collapsed ? 'lg:justify-center lg:px-2' : 'justify-between'
          }`}
        >
          <Link
            to="/dashboard"
            onClick={closeMenu}
            className="flex items-center focus:outline-none focus-visible:ring-2 focus-visible:ring-brand-500 rounded-lg"
            aria-label="CareerGuard AI dashboard"
          >
            <span className={collapsed ? 'lg:hidden' : ''}>
              <ShieldLogo size="sm" />
            </span>
            {collapsed && (
              <span className="hidden lg:inline-flex">
                <ShieldLogo size="sm" showWordmark={false} />
              </span>
            )}
          </Link>

          <button
            type="button"
            onClick={closeMenu}
            aria-label="Close menu"
            className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-100 focus:outline-none focus-visible:ring-2 focus-visible:ring-brand-500 lg:hidden"
          >
            <X className="h-5 w-5" aria-hidden="true" />
          </button>
        </div>

        {/* Navigation links */}
        <nav aria-label="Main navigation" className="flex-1 space-y-1 overflow-y-auto p-3">
          {!collapsed && (
            <p className="px-3 pb-1.5 pt-1 text-[11px] font-semibold uppercase tracking-wider text-slate-400">
              Workspace
            </p>
          )}
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon
            return (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.end}
                onClick={closeMenu}
                title={collapsed ? item.label : undefined}
                className={({ isActive }) =>
                  `group flex w-full items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-medium transition focus:outline-none focus-visible:ring-2 focus-visible:ring-brand-500 ${
                    collapsed ? 'lg:justify-center lg:px-2' : ''
                  } ${
                    isActive
                      ? 'bg-navy-900 text-white shadow-xs'
                      : 'text-slate-600 hover:bg-slate-100/80 hover:text-slate-900'
                  }`
                }
              >
                {({ isActive }) => (
                  <>
                    <Icon
                      className={`h-4 w-4 shrink-0 ${
                        isActive ? 'text-teal-300' : 'text-slate-400 group-hover:text-slate-600'
                      }`}
                      aria-hidden="true"
                    />
                    <span className={collapsed ? 'truncate lg:hidden' : 'truncate'}>
                      {item.label}
                    </span>
                  </>
                )}
              </NavLink>
            )
          })}
        </nav>

        {/* User profile & sign-out footer */}
        <div className="border-t border-slate-200/80 p-3">
          <Link
            to="/profile"
            onClick={closeMenu}
            title={collapsed ? `${displayName} (${displayEmail})` : undefined}
            className={`mb-2 flex items-center gap-3 rounded-xl border border-slate-200/80 bg-slate-50/70 p-2.5 transition hover:border-slate-300 hover:bg-slate-100/70 focus:outline-none focus-visible:ring-2 focus-visible:ring-brand-500 ${
              collapsed ? 'lg:justify-center lg:p-2' : ''
            }`}
          >
            <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-navy-900 text-xs font-semibold text-white">
              {initials}
            </span>
            <div className={`min-w-0 flex-1 ${collapsed ? 'lg:hidden' : ''}`}>
              <div className="flex items-center gap-1.5">
                <p className="truncate text-xs font-semibold text-slate-900">{displayName}</p>
                {profile?.role && (
                  <Badge variant={profile.role === 'admin' ? 'teal' : 'brand'} className="px-1.5 py-0 text-[10px] capitalize">
                    {profile.role}
                  </Badge>
                )}
              </div>
              {displayEmail && (
                <p className="truncate text-[11px] text-slate-500" title={displayEmail}>
                  {displayEmail}
                </p>
              )}
            </div>
          </Link>

          <button
            type="button"
            onClick={() => {
              setLogoutError(null)
              setLogoutConfirmOpen(true)
            }}
            disabled={loggingOut}
            title={collapsed ? 'Logout' : undefined}
            className={`flex w-full items-center gap-3 rounded-xl px-3 py-2 text-sm font-medium text-slate-600 transition hover:bg-rose-50 hover:text-rose-700 focus:outline-none focus-visible:ring-2 focus-visible:ring-brand-500 disabled:cursor-not-allowed disabled:opacity-60 ${
              collapsed ? 'lg:justify-center lg:px-2' : ''
            }`}
          >
            {loggingOut ? (
              <Spinner className="h-4 w-4 shrink-0" />
            ) : (
              <LogOut className="h-4 w-4 shrink-0" aria-hidden="true" />
            )}
            <span className={collapsed ? 'lg:hidden' : ''}>
              {loggingOut ? 'Signing out…' : 'Logout'}
            </span>
          </button>

          {logoutError && (
            <p role="alert" className="mt-2 px-2 text-xs text-rose-600">
              {logoutError}
            </p>
          )}
        </div>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        {/* Top navigation bar across mobile, tablet, and desktop */}
        <header className="sticky top-0 z-20 flex h-16 items-center justify-between gap-4 border-b border-slate-200/80 bg-white/90 px-4 backdrop-blur-sm sm:px-6 lg:px-8">
          <div className="flex min-w-0 items-center gap-3">
            <button
              type="button"
              onClick={() => setMenuOpen(true)}
              aria-label="Open menu"
              aria-controls="app-sidebar"
              aria-expanded={menuOpen}
              className="rounded-lg p-2 text-slate-600 hover:bg-slate-100 focus:outline-none focus-visible:ring-2 focus-visible:ring-brand-500 lg:hidden"
            >
              <Menu className="h-5 w-5" aria-hidden="true" />
            </button>

            <button
              type="button"
              onClick={toggleCollapsed}
              aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
              aria-pressed={collapsed}
              className="hidden rounded-lg p-2 text-slate-500 transition hover:bg-slate-100 hover:text-slate-800 focus:outline-none focus-visible:ring-2 focus-visible:ring-brand-500 lg:inline-flex"
            >
              {collapsed ? (
                <PanelLeftOpen className="h-4 w-4" aria-hidden="true" />
              ) : (
                <PanelLeftClose className="h-4 w-4" aria-hidden="true" />
              )}
            </button>

            <div className="min-w-0">
              <p className="truncate text-sm font-semibold text-slate-900 sm:text-base">
                {pageTitle}
              </p>
            </div>
          </div>

          <div className="flex items-center gap-3">
            {location.pathname !== '/analyze' && (
              <Link
                to="/analyze"
                className="inline-flex items-center gap-1.5 rounded-xl bg-brand-600 px-3.5 py-2 text-xs font-semibold text-white shadow-xs transition hover:bg-brand-700 focus:outline-none focus-visible:ring-2 focus-visible:ring-brand-500 focus-visible:ring-offset-2 sm:text-sm"
              >
                <Plus className="h-4 w-4" aria-hidden="true" />
                <span className="hidden sm:inline">Analyse Job</span>
                <span className="sm:hidden">Analyse</span>
              </Link>
            )}

            <Link
              to="/profile"
              className="hidden items-center gap-2 rounded-xl border border-slate-200 bg-slate-50/70 px-2.5 py-1.5 text-xs font-medium text-slate-700 transition hover:border-slate-300 hover:bg-slate-100 sm:inline-flex"
            >
              <span className="flex h-6 w-6 items-center justify-center rounded-md bg-navy-900 text-[11px] font-semibold text-white">
                {initials}
              </span>
              <span className="max-w-[9rem] truncate">{displayName}</span>
            </Link>
          </div>
        </header>

        <main className="flex-1 px-4 pt-6 pb-24 sm:px-6 lg:px-8 lg:pt-8 lg:pb-24">
          <div className="mx-auto max-w-6xl">
            <Outlet />
          </div>
        </main>
      </div>

      <VoiceAssistant />
      <HelpChatbot />

      <ConfirmDialog
        open={logoutConfirmOpen}
        onClose={() => {
          setLogoutError(null)
          setLogoutConfirmOpen(false)
        }}
        onConfirm={handleLogout}
        title="Are you sure you want to log out?"
        description="You will need to sign in again to access your CareerGuard AI workspace."
        confirmLabel="Log Out"
        busyLabel="Signing out…"
        busy={loggingOut}
        error={logoutError}
      />
    </div>
  )
}
