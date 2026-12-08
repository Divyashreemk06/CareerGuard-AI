import { render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { getDashboardSummary } from '../services/dashboard'
import { getProfile } from '../services/profile'
import { getResumeSkills } from '../services/resume'
import CareerRecommendationsPage from './CareerRecommendationsPage'

vi.mock('../services/profile', () => ({ getProfile: vi.fn() }))
vi.mock('../services/dashboard', () => ({ getDashboardSummary: vi.fn() }))
vi.mock('../services/resume', async () => {
  const actual = await vi.importActual('../services/resume')
  return {
    ...actual,
    getResumeSkills: vi.fn(),
    extractResumeSkills: vi.fn(),
  }
})

describe('CareerRecommendationsPage', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    getProfile.mockResolvedValue({ college: 'RVCE' })
    getDashboardSummary.mockResolvedValue({ total_analyses: 2, high_risk_count: 1 })
  })

  it('displays synced resume skills and removes legacy v1.0 disabled warning', async () => {
    getResumeSkills.mockResolvedValueOnce({
      file_name: 'asha_cv.pdf',
      technical_skills: ['Git', 'FastAPI', 'SQL'],
      programming_languages: ['Python', 'SQL'],
      frameworks: ['FastAPI'],
      tools: ['Git', 'GitHub'],
      competencies: ['REST APIs', 'Unit Testing'],
    })

    render(
      <MemoryRouter>
        <CareerRecommendationsPage />
      </MemoryRouter>,
    )

    expect(await screen.findByText(/resume skills synced \(asha_cv\.pdf\)/i)).toBeInTheDocument()
    expect(screen.queryByText(/not enabled in the current api contract/i)).not.toBeInTheDocument()
    await waitFor(() => {
      // FastAPI + Git + SQL + Unit Testing matched 4/6 track skills -> 67%
      expect(screen.getByText(/4\/6 \(67%\)/)).toBeInTheDocument()
    })
  })
})
