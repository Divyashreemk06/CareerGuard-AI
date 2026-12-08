import { render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { UserDataContext } from '../context/UserDataContext'
import { getDashboardSummary } from '../services/dashboard'
import { getProfile } from '../services/profile'
import DashboardPage from './DashboardPage'

vi.mock('../services/dashboard', () => ({
  getDashboardSummary: vi.fn(),
}))

vi.mock('../services/profile', () => ({
  getProfile: vi.fn(),
}))

const SUMMARY = {
  total_analyses: 4,
  by_risk_level: { low: 2, medium: 1, high: 1 },
  by_posting_type: { job: 2, internship: 2 },
  total_reports: 1,
  recent_analyses: [],
}

describe('DashboardPage', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    getDashboardSummary.mockResolvedValue(SUMMARY)
  })

  it('displays personalized full name greeting instead of email and shows Edit Profile shortcut', async () => {
    getProfile.mockResolvedValueOnce({
      id: 'u1',
      email: 'student@example.com',
      full_name: 'Karthik Rao',
      college: 'BMS College',
      profile_completion: 12,
      role: 'user',
    })

    render(
      <MemoryRouter>
        <DashboardPage />
      </MemoryRouter>,
    )

    const heading = await screen.findByRole('heading', { level: 1 })
    expect(heading).toHaveTextContent('Welcome back, Karthik Rao!')
    expect(screen.queryByText('student@example.com')).not.toBeInTheDocument()
    expect(await screen.findByText('12%')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /edit profile/i })).toHaveAttribute('href', '/profile')
  })

  it('falls back to "Welcome back!" when full_name is missing without exposing email as primary heading', async () => {
    getProfile.mockResolvedValueOnce({
      id: 'u1',
      email: 'hidden@example.com',
      full_name: null,
      college: null,
      profile_completion: 0,
      role: 'user',
    })

    render(
      <MemoryRouter>
        <DashboardPage />
      </MemoryRouter>,
    )

    const heading = await screen.findByRole('heading', { level: 1 })
    expect(heading).toHaveTextContent('Welcome back!')
    expect(screen.queryByText('hidden@example.com')).not.toBeInTheDocument()
  })

  it('reflects UserDataContext profile updates immediately without reloading', async () => {
    const contextValue = {
      profile: {
        id: 'u1',
        email: 'student@example.com',
        full_name: 'Meera Nair',
        college: 'NITK',
        profile_completion: 47,
        role: 'user',
      },
      refreshProfile: vi.fn(),
    }

    render(
      <MemoryRouter>
        <UserDataContext.Provider value={contextValue}>
          <DashboardPage />
        </UserDataContext.Provider>
      </MemoryRouter>,
    )

    expect(await screen.findByRole('heading', { level: 1 })).toHaveTextContent(
      'Welcome back, Meera Nair!',
    )
    expect(await screen.findByText('47%')).toBeInTheDocument()
    expect(getProfile).not.toHaveBeenCalled()
  })
})
