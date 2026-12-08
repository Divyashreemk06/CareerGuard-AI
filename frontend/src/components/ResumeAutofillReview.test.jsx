import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { getResume, uploadResume } from '../services/resume'
import ResumeAutofillReview from './ResumeAutofillReview'
import ResumeSection from './ResumeSection'

vi.mock('../services/resume', async () => {
  const actual = await vi.importActual('../services/resume')
  return {
    ...actual,
    getResume: vi.fn(),
    uploadResume: vi.fn(),
  }
})

const SAMPLE_PARSED_DATA = {
  personal_info: {
    full_name: 'Ananya Deshmukh',
    email: 'ananya@example.edu',
    phone_number: '+91 9876543210',
    location: 'Bengaluru, Karnataka',
    linkedin_url: 'https://linkedin.com/in/ananyadeshmukh',
    github_url: 'https://github.com/ananyad',
    portfolio_url: 'https://ananya.dev',
  },
  education: [
    {
      institution_name: 'R.V. College of Engineering',
      degree: 'B.E.',
      specialization: 'Computer Science and Engineering',
      graduation_year: 2026,
      cgpa_or_percentage: '9.15/10',
    },
    {
      institution_name: 'National Public School',
      degree: 'Class XII',
      specialization: null,
      graduation_year: 2022,
      cgpa_or_percentage: '96.4%',
    },
  ],
  skills: {
    programming_languages: ['Python', 'TypeScript'],
    frameworks: ['FastAPI', 'React'],
    databases: ['PostgreSQL'],
    development_tools: ['Docker'],
    cloud_platforms: ['AWS'],
    other_skills: ['REST APIs'],
  },
  work_experience: [
    {
      company_name: 'FinSecure Labs',
      job_title: 'Software Engineering Intern',
      duration: 'May 2025 - Jul 2025',
      responsibilities: ['Built FastAPI microservices for KYC checks.'],
      achievements: [],
    },
  ],
  projects: [
    {
      project_name: 'CareerGuard Classifier',
      description: 'Built NLP job-scam detector.',
      technologies_used: ['FastAPI', 'React'],
      project_url: null,
    },
  ],
  certifications: [
    {
      certification_name: 'AWS Certified Cloud Practitioner',
      issuing_organization: 'Amazon Web Services',
      completion_date: '2025',
    },
  ],
  career_objective: 'Aspiring backend engineer building secure systems.',
  unidentified_fields: ['usn'],
  profile_autofill: {
    full_name: 'Ananya Deshmukh',
    phone_number: '+91 9876543210',
    college_name: 'R.V. College of Engineering',
    degree: 'B.E.',
    department: 'Computer Science and Engineering',
    academic_year: null,
    semester: null,
    usn: null,
    graduation_year: 2026,
    career_objective: 'Aspiring backend engineer building secure systems.',
    career_interests: ['Backend Systems'],
    technical_skills: ['FastAPI', 'React', 'PostgreSQL', 'Docker', 'AWS'],
    programming_languages: ['Python', 'TypeScript'],
    specialization: 'Computer Science and Engineering',
    linkedin_url: 'https://linkedin.com/in/ananyadeshmukh',
    github_url: 'https://github.com/ananyad',
    portfolio_url: 'https://ananya.dev',
  },
  requires_ocr: false,
  parsing_notes: [],
}

describe('ResumeAutofillReview', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('protects existing profile values by default and allows editing/removing before applying', async () => {
    const user = userEvent.setup()
    const onApplyToProfile = vi.fn().mockResolvedValueOnce({})

    const existingProfile = {
      full_name: 'Existing Student Name',
      college: 'Existing Institute',
      degree: null,
      graduation_year: null,
      career_objective: 'Keep my custom objective.',
      programming_languages: [],
      technical_skills: [],
    }

    render(
      <ResumeAutofillReview
        parsedData={SAMPLE_PARSED_DATA}
        profile={existingProfile}
        onApplyToProfile={onApplyToProfile}
        onClose={() => {}}
      />,
    )

    // Existing differing fields remain unchecked ("Keep existing")
    const fullNameCheckbox = screen.getByRole('checkbox', { name: /apply full name/i })
    const collegeCheckbox = screen.getByRole('checkbox', { name: /apply college/i })
    const objectiveCheckbox = screen.getByRole('checkbox', { name: /apply career objective/i })
    expect(fullNameCheckbox).not.toBeChecked()
    expect(collegeCheckbox).not.toBeChecked()
    expect(objectiveCheckbox).not.toBeChecked()

    // Empty profile fields are checked by default
    expect(screen.getByRole('checkbox', { name: /apply degree/i })).toBeChecked()
    expect(screen.getByRole('checkbox', { name: /apply graduation year/i })).toBeChecked()

    // Education, Experience, Projects, Certifications, Unidentified sections render cleanly
    expect(screen.getByText('Education (2)')).toBeInTheDocument()
    expect(screen.getByText('Work Experience (1)')).toBeInTheDocument()
    expect(screen.getByText('Projects (1)')).toBeInTheDocument()
    expect(screen.getByText('Certifications (1)')).toBeInTheDocument()
    expect(screen.getByText('Usn')).toBeInTheDocument()

    // Edit Degree before applying
    const degreeInput = screen.getByLabelText('Extracted Degree')
    await user.clear(degreeInput)
    await user.type(degreeInput, 'B.Tech')

    // Remove one extracted skill chip (AWS)
    await user.click(screen.getByRole('button', { name: /remove aws from technical skills/i }))

    // Click Apply opens confirmation dialog instead of writing immediately
    await user.click(screen.getByRole('button', { name: /apply to profile/i }))
    expect(
      await screen.findByText('Are you sure you want to update your profile?'),
    ).toBeInTheDocument()
    expect(onApplyToProfile).not.toHaveBeenCalled()

    // Cancelling preserves existing profile data and does not call API
    await user.click(screen.getByRole('button', { name: /^cancel$/i }))
    await waitFor(() => {
      expect(
        screen.queryByText('Are you sure you want to update your profile?'),
      ).not.toBeInTheDocument()
    })
    expect(onApplyToProfile).not.toHaveBeenCalled()

    // Re-open confirmation and confirm update
    await user.click(screen.getByRole('button', { name: /apply to profile/i }))
    expect(
      await screen.findByText('Are you sure you want to update your profile?'),
    ).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: /confirm update/i }))

    await waitFor(() => {
      expect(onApplyToProfile).toHaveBeenCalledTimes(1)
    })

    const payload = onApplyToProfile.mock.calls[0][0]
    expect(payload.degree).toBe('B.Tech')
    expect(payload.graduation_year).toBe(2026)
    expect(payload.technical_skills).not.toContain('AWS')
    expect(payload.programming_languages).toEqual(['Python', 'TypeScript'])
    // Protected existing fields are NOT overwritten
    expect(payload.full_name).toBeUndefined()
    expect(payload.college).toBeUndefined()
    expect(payload.career_objective).toBeUndefined()
  })

  it('displays OCR warning when scanned PDF has no selectable text', () => {
    render(
      <ResumeAutofillReview
        parsedData={{
          ...SAMPLE_PARSED_DATA,
          requires_ocr: true,
          profile_autofill: {},
        }}
        profile={{}}
        onApplyToProfile={vi.fn()}
      />,
    )

    expect(screen.getByText(/likely a scanned image pdf/i)).toBeInTheDocument()
  })

  it('auto-opens review UI after ResumeSection upload and applies approved fields', async () => {
    const user = userEvent.setup()
    getResume.mockResolvedValueOnce(null)
    uploadResume.mockResolvedValueOnce({
      id: 'res-99',
      file_name: 'ananya.pdf',
      file_type: 'pdf',
      file_size: 12000,
      size_bytes: 12000,
      extraction_status: 'completed',
      extracted_char_count: 1450,
      parsed_data: SAMPLE_PARSED_DATA,
      created_at: '2026-12-04T06:00:00Z',
      updated_at: '2026-12-04T06:00:00Z',
    })
    const onProfileApplied = vi.fn().mockResolvedValueOnce({
      full_name: 'Existing Name',
      degree: 'B.E.',
    })

    const { container } = render(
      <ResumeSection
        profile={{ full_name: 'Existing Name' }}
        onProfileApplied={onProfileApplied}
      />,
    )

    await screen.findByText('You have not uploaded a resume yet.')
    const fileInput = container.querySelector('input[type="file"]')
    await user.upload(
      fileInput,
      new File(['%PDF-1.4 content'], 'ananya.pdf', { type: 'application/pdf' }),
    )
    await user.click(screen.getByRole('button', { name: /upload resume/i }))

    expect(
      await screen.findByRole('region', { name: /resume autofill review/i }),
    ).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: /apply to profile/i }))
    expect(
      await screen.findByText('Are you sure you want to update your profile?'),
    ).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: /confirm update/i }))

    await waitFor(() => {
      expect(onProfileApplied).toHaveBeenCalledTimes(1)
    })
    expect(
      await screen.findByText('Selected resume details were applied to your profile.'),
    ).toBeInTheDocument()
  })
})
