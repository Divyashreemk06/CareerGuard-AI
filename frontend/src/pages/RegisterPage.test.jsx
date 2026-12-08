import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { useAuth } from '../hooks/useAuth'
import { updateProfile } from '../services/profile'
import RegisterPage from './RegisterPage'

const mockSignUp = vi.fn()

vi.mock('../hooks/useAuth', () => ({
  useAuth: vi.fn(),
}))

vi.mock('../services/profile', () => ({
  updateProfile: vi.fn(),
}))

function renderRegister() {
  return render(
    <MemoryRouter>
      <RegisterPage />
    </MemoryRouter>,
  )
}

describe('RegisterPage signup', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    useAuth.mockReturnValue({
      configured: true,
      signUp: mockSignUp,
    })
    updateProfile.mockResolvedValue({})
  })

  it('collects only full name, email, password, and confirm password without academic or phone steps', async () => {
    const user = userEvent.setup()
    mockSignUp.mockResolvedValueOnce({
      data: {
        user: { id: 'user-new-1', identities: [{ id: 'ident-1' }] },
        session: { access_token: 'jwt-new-token' },
      },
      error: null,
    })

    renderRegister()

    // No phone number or academic fields appear in signup
    expect(screen.queryByLabelText(/phone number/i)).not.toBeInTheDocument()
    expect(screen.queryByLabelText(/college/i)).not.toBeInTheDocument()
    expect(screen.queryByLabelText(/^degree$/i)).not.toBeInTheDocument()
    expect(screen.queryByLabelText(/technical skills/i)).not.toBeInTheDocument()

    // Empty submission validates required fields
    await user.click(screen.getByRole('button', { name: /create account/i }))
    expect(screen.getByText('Full name is required.')).toBeInTheDocument()
    expect(screen.getByText('Email is required.')).toBeInTheDocument()
    expect(screen.getByText('Password is required.')).toBeInTheDocument()
    expect(screen.getByText('Please confirm your password.')).toBeInTheDocument()

    await user.type(screen.getByLabelText(/full name/i), 'Asha Rao')
    await user.type(screen.getByLabelText(/^email$/i), 'asha.rao@example.edu')
    await user.type(screen.getByLabelText(/^password$/i), 'SecurePass123')
    await user.type(screen.getByLabelText(/confirm password/i), 'SecurePass123')
    await user.click(screen.getByRole('button', { name: /create account/i }))

    await waitFor(() => {
      expect(mockSignUp).toHaveBeenCalledWith('asha.rao@example.edu', 'SecurePass123', {
        full_name: 'Asha Rao',
      })
    })
    await waitFor(() => {
      expect(updateProfile).toHaveBeenCalledWith({ full_name: 'Asha Rao' })
    })
  }, 15000)

  it('handles duplicate accounts and email verification notice cleanly', async () => {
    const user = userEvent.setup()
    mockSignUp
      .mockResolvedValueOnce({
        data: { user: { id: 'dup', identities: [] }, session: null },
        error: null,
      })
      .mockResolvedValueOnce({
        data: { user: { id: 'u2', identities: [{ id: 'id-2' }] }, session: null },
        error: null,
      })

    renderRegister()

    await user.type(screen.getByLabelText(/full name/i), 'Asha Rao')
    await user.type(screen.getByLabelText(/^email$/i), 'asha.rao@example.edu')
    await user.type(screen.getByLabelText(/^password$/i), 'SecurePass123')
    await user.type(screen.getByLabelText(/confirm password/i), 'SecurePass123')

    await user.click(screen.getByRole('button', { name: /create account/i }))
    expect(await screen.findByText(/this email cannot be registered/i)).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: /create account/i }))
    expect(await screen.findByText(/check your email/i)).toBeInTheDocument()
  }, 15000)
})
