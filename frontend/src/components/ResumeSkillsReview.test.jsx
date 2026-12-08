import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import {
  extractResumeSkills,
  getResumeSkills,
  updateResumeSkills,
} from '../services/resume'
import ResumeSkillsReview from './ResumeSkillsReview'

vi.mock('../services/resume', async () => {
  const actual = await vi.importActual('../services/resume')
  return {
    ...actual,
    getResumeSkills: vi.fn(),
    extractResumeSkills: vi.fn(),
    updateResumeSkills: vi.fn(),
  }
})

const BASE_SKILLS = {
  resume_id: 'res-1',
  file_name: 'asha_resume.pdf',
  file_type: 'pdf',
  extraction_status: 'completed',
  extraction_method: 'deterministic',
  gemini_configured: false,
  gemini_enhanced: false,
  user_corrected: false,
  persisted: true,
  technical_skills: ['Python', 'FastAPI'],
  programming_languages: ['Python'],
  frameworks: ['FastAPI'],
  tools: ['Docker'],
  competencies: ['REST APIs'],
  notes: [],
}

describe('ResumeSkillsReview', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('extracts skills from private storage, lets user add/remove skills, and saves corrections', async () => {
    const user = userEvent.setup()
    const onApplyToProfile = vi.fn().mockResolvedValue({})
    getResumeSkills.mockResolvedValueOnce(BASE_SKILLS)
    extractResumeSkills.mockResolvedValueOnce({
      ...BASE_SKILLS,
      tools: ['Docker', 'PostgreSQL'],
      technical_skills: ['Python', 'FastAPI', 'PostgreSQL'],
    })
    updateResumeSkills.mockResolvedValueOnce({
      ...BASE_SKILLS,
      user_corrected: true,
      extraction_method: 'manual_review',
      programming_languages: ['Python', 'SQL'],
      tools: ['PostgreSQL'],
      technical_skills: ['Python', 'FastAPI', 'PostgreSQL', 'SQL'],
    })

    render(<ResumeSkillsReview onApplyToProfile={onApplyToProfile} />)

    expect(await screen.findByText('Extracted Resume Skills')).toBeInTheDocument()
    expect(screen.getByText(/gemini ai enhancement is optional/i)).toBeInTheDocument()

    // Re-extract from storage
    await user.click(screen.getByRole('button', { name: /re-extract from storage/i }))
    await waitFor(() => {
      expect(extractResumeSkills).toHaveBeenCalledWith({ useGemini: false })
    })
    expect((await screen.findAllByText('PostgreSQL')).length).toBeGreaterThanOrEqual(1)

    // Remove Docker from Tools
    await user.click(screen.getByRole('button', { name: /remove docker from tools, databases & cloud/i }))

    // Add SQL to Programming Languages
    await user.type(screen.getByLabelText(/add skill to programming languages/i), 'SQL')
    await user.click(screen.getByRole('button', { name: /add to programming languages/i }))

    // Save corrected skills
    await user.click(screen.getByRole('button', { name: /save corrected skills/i }))
    await waitFor(() => {
      expect(updateResumeSkills).toHaveBeenCalledWith(
        expect.objectContaining({
          programming_languages: ['Python', 'SQL'],
          tools: ['PostgreSQL'],
        }),
      )
    })
    expect(await screen.findByText('Reviewed & Saved')).toBeInTheDocument()
  })
})
