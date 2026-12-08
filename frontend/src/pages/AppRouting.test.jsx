import { render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { useAuth } from '../hooks/useAuth'
import App from '../App'

vi.mock('../hooks/useAuth', () => ({
  useAuth: vi.fn(),
}))

vi.mock('../context/AuthContext', () => ({
  AuthProvider: ({ children }) => children,
}))

vi.mock('../context/UserDataContext', () => ({
  UserDataProvider: ({ children }) => children,
  useOptionalUserData: () => null,
}))

vi.mock('../components/DashboardLayout', async () => {
  const { Outlet } = await vi.importActual('react-router-dom')
  return {
    default: () => (
      <div data-testid="workspace-layout">
        <Outlet />
      </div>
    ),
  }
})

vi.mock('./DashboardPage', () => ({
  default: () => <h1>Dashboard Workspace</h1>,
}))

vi.mock('./ProfilePage', () => ({
  default: () => <h1>Profile Workspace</h1>,
}))

describe('App entry and route guards', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('redirects unauthenticated users from / directly to Sign In without showing placeholder text', () => {
    useAuth.mockReturnValue({
      user: null,
      loading: false,
      configured: true,
      linkError: null,
      clearLinkError: vi.fn(),
      signIn: vi.fn(),
    })

    render(
      <MemoryRouter initialEntries={['/']}>
        <App />
      </MemoryRouter>,
    )

    expect(screen.queryByText(/frontend setup is complete/i)).not.toBeInTheDocument()
    expect(screen.getByRole('heading', { name: /welcome back/i })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /^sign in$/i })).toBeInTheDocument()
  })

  it('redirects authenticated users from / directly to Dashboard', () => {
    useAuth.mockReturnValue({
      user: { id: 'user-1', email: 'asha@example.edu' },
      loading: false,
      configured: true,
    })

    render(
      <MemoryRouter initialEntries={['/']}>
        <App />
      </MemoryRouter>,
    )

    expect(screen.getByRole('heading', { name: 'Dashboard Workspace' })).toBeInTheDocument()
    expect(screen.queryByText(/frontend setup is complete/i)).not.toBeInTheDocument()
  })

  it('redirects unauthenticated users accessing protected routes to Sign In', () => {
    useAuth.mockReturnValue({
      user: null,
      loading: false,
      configured: true,
      linkError: null,
      clearLinkError: vi.fn(),
      signIn: vi.fn(),
    })

    render(
      <MemoryRouter initialEntries={['/profile']}>
        <App />
      </MemoryRouter>,
    )

    expect(screen.getByRole('heading', { name: /welcome back/i })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /^sign in$/i })).toBeInTheDocument()
    expect(screen.queryByText('Profile Workspace')).not.toBeInTheDocument()
  })

  it('allows navigating to /register when unauthenticated and preserves 4-field signup', () => {
    useAuth.mockReturnValue({
      user: null,
      loading: false,
      configured: true,
      signUp: vi.fn(),
    })

    render(
      <MemoryRouter initialEntries={['/register']}>
        <App />
      </MemoryRouter>,
    )

    expect(screen.getByRole('heading', { name: /create your account/i })).toBeInTheDocument()
    expect(screen.getByLabelText(/full name/i)).toBeInTheDocument()
    expect(screen.getByLabelText(/^email$/i)).toBeInTheDocument()
  })
})
