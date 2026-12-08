import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { useAuth } from '../hooks/useAuth'
import { getProfile } from '../services/profile'
import DashboardLayout from './DashboardLayout'

const mockNavigate = vi.fn()
const mockSignOut = vi.fn()

vi.mock('react-router-dom', async () => {
  const actual = await vi.importActual('react-router-dom')
  return {
    ...actual,
    useNavigate: () => mockNavigate,
  }
})

vi.mock('../hooks/useAuth', () => ({
  useAuth: vi.fn(),
}))

vi.mock('../services/profile', () => ({
  getProfile: vi.fn(),
}))

vi.mock('./HelpChatbot', () => ({
  default: () => null,
}))

describe('DashboardLayout logout confirmation', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    useAuth.mockReturnValue({
      user: { id: 'u1', email: 'asha@example.edu' },
      signOut: mockSignOut,
    })
    getProfile.mockResolvedValue({
      id: 'u1',
      email: 'asha@example.edu',
      full_name: 'Asha Rao',
      role: 'user',
    })
    mockSignOut.mockResolvedValue({ error: null })
  })

  it('asks for confirmation before logging out and preserves session on Cancel', async () => {
    const user = userEvent.setup()

    render(
      <MemoryRouter initialEntries={['/dashboard']}>
        <Routes>
          <Route element={<DashboardLayout />}>
            <Route path="/dashboard" element={<div>Workspace Home</div>} />
          </Route>
        </Routes>
      </MemoryRouter>,
    )

    expect(await screen.findByText('Workspace Home')).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: /^logout$/i }))
    expect(await screen.findByText('Are you sure you want to log out?')).toBeInTheDocument()

    // Cancel keeps user signed in
    await user.click(screen.getByRole('button', { name: /^cancel$/i }))
    expect(mockSignOut).not.toHaveBeenCalled()

    // Confirm signs out and redirects to /login
    await user.click(screen.getByRole('button', { name: /^logout$/i }))
    await user.click(screen.getByRole('button', { name: /^log out$/i }))

    await waitFor(() => {
      expect(mockSignOut).toHaveBeenCalledTimes(1)
      expect(mockNavigate).toHaveBeenCalledWith('/login', { replace: true })
    })
  })
})
