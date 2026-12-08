import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { useAuth } from '../hooks/useAuth'
import LoginPage from './LoginPage'

const mockSignIn = vi.fn()

vi.mock('../hooks/useAuth', () => ({
  useAuth: vi.fn(),
}))

function renderLogin() {
  return render(
    <MemoryRouter>
      <LoginPage />
    </MemoryRouter>,
  )
}

describe('LoginPage', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    useAuth.mockReturnValue({
      configured: true,
      signIn: mockSignIn,
      linkError: null,
      clearLinkError: vi.fn(),
    })
  })

  it('surfaces an actionable configuration message when Supabase returns Invalid API key', async () => {
    const user = userEvent.setup()
    mockSignIn.mockResolvedValueOnce({
      data: { user: null, session: null },
      error: { status: 401, message: 'Invalid API key' },
    })

    renderLogin()

    await user.type(screen.getByLabelText(/^email$/i), 'student@example.edu')
    await user.type(screen.getByLabelText(/^password$/i), 'SecretPass123')
    await user.click(screen.getByRole('button', { name: /^sign in$/i }))

    await waitFor(() => {
      expect(mockSignIn).toHaveBeenCalledWith('student@example.edu', 'SecretPass123')
    })
    expect(await screen.findByRole('alert')).toHaveTextContent(
      /supabase rejected vite_supabase_anon_key/i,
    )
  })
})
