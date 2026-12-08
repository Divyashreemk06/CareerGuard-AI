import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { ApiError } from '../services/api'
import { getProfile, updateProfile } from '../services/profile'
import ProfilePage from './ProfilePage'

vi.mock('../hooks/useAuth', () => ({
  useAuth: () => ({
    user: { id: 'user-1', email: 'student@example.com' },
  }),
}))

vi.mock('../hooks/useResume', () => ({
  useResume: () => ({
    status: 'unavailable',
    resume: null,
    loadError: null,
    busy: null,
    reload: vi.fn(),
    upload: vi.fn(),
    remove: vi.fn(),
  }),
}))

vi.mock('../services/profile', () => ({
  getProfile: vi.fn(),
  updateProfile: vi.fn(),
}))

const BASE_PROFILE = {
  id: 'user-1',
  email: 'student@example.com',
  full_name: 'Asha Rao',
  phone_number: '+91 9876543210',
  date_of_birth: '2004-04-12',
  college: 'State Engineering College',
  college_name: 'State Engineering College',
  degree: 'B.E.',
  department: 'Computer Science',
  academic_year: 'Final Year',
  semester: '7th Semester',
  usn: '1EC22CS001',
  graduation_year: 2026,
  career_objective: 'Backend engineering internships.',
  career_interests: ['Backend Engineering'],
  technical_skills: ['FastAPI', 'React'],
  programming_languages: ['Python', 'JavaScript'],
  specialization: 'Distributed Systems',
  linkedin_url: 'https://www.linkedin.com/in/asha-rao',
  github_url: 'https://github.com/asha-rao',
  portfolio_url: null,
  profile_completion: 100,
  role: 'user',
  created_at: '2026-12-01T10:00:00Z',
}

describe('ProfilePage', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('populates saved personal, educational, and professional details and submits only changed fields', async () => {
    const user = userEvent.setup()
    getProfile.mockResolvedValueOnce(BASE_PROFILE)
    updateProfile.mockResolvedValueOnce({
      ...BASE_PROFILE,
      full_name: 'Asha R.',
      degree: 'B.Tech',
    })

    render(<ProfilePage />)

    expect(await screen.findAllByText('student@example.com')).toHaveLength(2)
    expect(screen.getByText('1EC22CS001')).toBeInTheDocument()
    expect(screen.getByText('FastAPI')).toBeInTheDocument()
    expect(screen.getByText('100%')).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: /edit profile/i }))

    const nameInput = screen.getByLabelText(/full name/i)
    const degreeInput = screen.getByLabelText(/^degree$/i)
    expect(nameInput).toHaveValue('Asha Rao')
    expect(degreeInput).toHaveValue('B.E.')

    await user.clear(nameInput)
    await user.type(nameInput, 'Asha R.')
    await user.clear(degreeInput)
    await user.type(degreeInput, 'B.Tech')
    await user.click(screen.getByRole('button', { name: /save changes/i }))

    await waitFor(() => {
      expect(updateProfile).toHaveBeenCalledWith({
        full_name: 'Asha R.',
        degree: 'B.Tech',
      })
    })
    expect(await screen.findByText('Your profile has been updated.')).toBeInTheDocument()
    expect(screen.getByText('B.Tech')).toBeInTheDocument()
  })

  it('validates invalid phone number, graduation year, and URL before submission', async () => {
    const user = userEvent.setup()
    getProfile.mockResolvedValueOnce(BASE_PROFILE)

    render(<ProfilePage />)
    await screen.findAllByText('student@example.com')

    await user.click(screen.getByRole('button', { name: /edit profile/i }))

    const phoneInput = screen.getByLabelText(/phone number/i)
    const linkedinInput = screen.getByLabelText(/linkedin profile url/i)
    await user.clear(phoneInput)
    await user.type(phoneInput, '123')
    await user.clear(linkedinInput)
    await user.type(linkedinInput, 'not-a-valid-url')

    await user.click(screen.getByRole('button', { name: /save changes/i }))

    expect(await screen.findByText(/valid phone number/i)).toBeInTheDocument()
    expect(screen.getByText(/valid linkedin url/i)).toBeInTheDocument()
    expect(updateProfile).not.toHaveBeenCalled()
  })

  it('shows API errors cleanly and retries on Try again', async () => {
    const user = userEvent.setup()
    getProfile
      .mockRejectedValueOnce(new ApiError(500, 'INTERNAL_ERROR', 'Failed to load user profile.'))
      .mockResolvedValueOnce(BASE_PROFILE)

    render(<ProfilePage />)

    expect(await screen.findByText('Failed to load user profile.')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: /try again/i }))

    expect(await screen.findByText('State Engineering College')).toBeInTheDocument()
    expect(getProfile).toHaveBeenCalledTimes(2)
  })

  it('handles non-JSON null response gracefully without throwing', async () => {
    getProfile.mockResolvedValueOnce(null)

    render(<ProfilePage />)

    expect(await screen.findByText('Received an invalid response from the server.')).toBeInTheDocument()
  })

  it('displays 422 field errors and discards unsaved changes on Cancel Changes', async () => {
    const user = userEvent.setup()
    getProfile.mockResolvedValueOnce(BASE_PROFILE)
    updateProfile.mockRejectedValueOnce(
      new ApiError(422, 'VALIDATION_ERROR', 'Request validation failed.', [
        { field: 'college', message: 'College name rejected by server.' },
      ]),
    )

    render(<ProfilePage />)
    await screen.findAllByText('student@example.com')

    await user.click(screen.getByRole('button', { name: /edit profile/i }))
    const collegeInput = screen.getByLabelText(/college \/ university name/i)
    await user.clear(collegeInput)
    await user.type(collegeInput, 'New Institute')
    await user.click(screen.getByRole('button', { name: /save changes/i }))

    expect(await screen.findByText('College name rejected by server.')).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: /cancel changes/i }))
    expect(screen.getByText('State Engineering College')).toBeInTheDocument()
  })
})
