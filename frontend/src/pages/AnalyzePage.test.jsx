import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { UserDataContext } from '../context/UserDataContext'
import { createAnalysis, extractPostingDocument, getAnalysis } from '../services/analyses'
import { DEFAULT_SETTINGS } from '../services/settings'
import AnalysisDetailPage from './AnalysisDetailPage'
import AnalyzePage from './AnalyzePage'

const mockNavigate = vi.fn()

vi.mock('react-router-dom', async () => {
  const actual = await vi.importActual('react-router-dom')
  return {
    ...actual,
    useNavigate: () => mockNavigate,
  }
})

vi.mock('../services/analyses', async () => {
  const actual = await vi.importActual('../services/analyses')
  return {
    ...actual,
    createAnalysis: vi.fn(),
    extractPostingDocument: vi.fn(),
    getAnalysis: vi.fn(),
  }
})

function renderAnalyze(settingsOverride = DEFAULT_SETTINGS, saveSettings = vi.fn()) {
  const value = {
    profile: null,
    settings: settingsOverride,
    saveSettings,
  }
  return {
    saveSettings,
    ...render(
      <UserDataContext.Provider value={value}>
        <MemoryRouter>
          <AnalyzePage />
        </MemoryRouter>
      </UserDataContext.Provider>,
    ),
  }
}

describe('AnalyzePage & Workspace Preferences', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('persists display mode & history saving toggles, changes interface density, and submits analysis', async () => {
    const user = userEvent.setup()
    const saveSettings = vi.fn(async (patch) => ({
      ...DEFAULT_SETTINGS,
      job_detection_preferences: {
        ...DEFAULT_SETTINGS.job_detection_preferences,
        ...patch.job_detection_preferences,
      },
    }))

    createAnalysis.mockResolvedValueOnce({
      id: 'an-1',
      posting_type: 'job',
      job_title: 'Backend Engineer',
      saved_to_history: false,
    })

    renderAnalyze(DEFAULT_SETTINGS, saveSettings)

    // Detailed mode renders Signals to include card
    expect(screen.getByText('Signals to include')).toBeInTheDocument()

    // Switch to Compact mode -> persists and hides verbose guide card
    await user.click(screen.getByRole('button', { name: /^compact$/i }))
    await waitFor(() => {
      expect(saveSettings).toHaveBeenCalledWith({
        job_detection_preferences: { default_risk_display: 'compact' },
      })
    })
    expect(screen.queryByText('Signals to include')).not.toBeInTheDocument()

    // Toggle history saving off -> persists and submits save_to_history: false
    await user.click(screen.getByRole('switch', { name: /save history/i }))
    await waitFor(() => {
      expect(saveSettings).toHaveBeenCalledWith({
        job_detection_preferences: { auto_save_history: false },
      })
    })

    await user.type(screen.getByLabelText(/job title/i), 'Backend Engineer')
    await user.type(
      screen.getByLabelText(/job description/i),
      'Build reliable Python FastAPI services and automated unit tests for production APIs.',
    )
    await user.click(screen.getByRole('button', { name: /analyse posting/i }))

    await waitFor(() => {
      expect(createAnalysis).toHaveBeenCalledWith(
        expect.objectContaining({
          job_title: 'Backend Engineer',
          save_to_history: false,
        }),
      )
      expect(mockNavigate).toHaveBeenCalledWith('/analyses/an-1', expect.any(Object))
    })
  })

  it('extracts text from uploaded PDF/DOCX offer documents without v1.0 disabled warning', async () => {
    const user = userEvent.setup()
    extractPostingDocument.mockResolvedValueOnce({
      file_name: 'offer.pdf',
      file_type: 'pdf',
      extraction_status: 'completed',
      extraction_note: 'Extracted 88 characters from PDF.',
      extracted_text:
        'Full-Stack Intern role at Verified Tech. Build React and FastAPI endpoints across 12 weeks.',
    })

    const { container } = renderAnalyze()

    await user.click(screen.getByRole('tab', { name: /offer \/ document upload/i }))
    expect(screen.queryByText(/not yet enabled/i)).not.toBeInTheDocument()

    const fileInput = container.querySelector('input[type="file"]')
    const pdfFile = new File(['%PDF-1.4 offer'], 'offer.pdf', { type: 'application/pdf' })
    await user.upload(fileInput, pdfFile)

    await waitFor(() => {
      expect(extractPostingDocument).toHaveBeenCalledWith(
        pdfFile,
        expect.objectContaining({ onProgress: expect.any(Function) }),
      )
    })
    expect(screen.getByLabelText(/job description/i)).toHaveValue(
      'Full-Stack Intern role at Verified Tech. Build React and FastAPI endpoints across 12 weeks.',
    )
  })

  it('auto-populates editable fields on genuine/fraud PDF upload and allows immediate analysis without re-entering description', async () => {
    const user = userEvent.setup()

    let resolveExtract
    extractPostingDocument.mockImplementationOnce(
      (_file, { onProgress }) =>
        new Promise((resolve) => {
          onProgress?.(60)
          resolveExtract = resolve
        }),
    )
    createAnalysis.mockResolvedValueOnce({
      id: 'an-pdf-genuine',
      posting_type: 'internship',
      job_title: 'Software Engineer Intern',
      saved_to_history: true,
    })

    const { container } = renderAnalyze()

    await user.click(screen.getByRole('tab', { name: /offer \/ document upload/i }))
    const fileInput = container.querySelector('input[type="file"]')
    const genuineFile = new File(['%PDF-1.4 genuine'], 'genuine_offer.pdf', { type: 'application/pdf' })
    await user.upload(fileInput, genuineFile)

    const progress = await screen.findByRole('progressbar', {
      name: /document upload and extraction progress/i,
    })
    expect(progress).toHaveAttribute('aria-valuenow', '60')

    resolveExtract({
      file_name: 'genuine_offer.pdf',
      file_type: 'pdf',
      extraction_status: 'completed',
      extraction_note: 'Extracted 165 characters from PDF.',
      extracted_text:
        'Software Engineer Intern at Verified Cloud Pvt Ltd in Bengaluru. Build FastAPI backend services and unit tests. Never pay any fee.',
      extracted_fields: {
        posting_type: 'internship',
        job_title: 'Software Engineer Intern',
        company_name: 'Verified Cloud Pvt Ltd',
        location: 'Bengaluru',
        salary_text: 'INR 30,000/month',
      },
    })

    expect(await screen.findByText(/pdf uploaded and text extracted successfully/i)).toBeInTheDocument()
    expect(screen.getByLabelText(/job title/i)).toHaveValue('Software Engineer Intern')
    expect(screen.getByLabelText(/company name/i)).toHaveValue('Verified Cloud Pvt Ltd')
    expect(screen.getByLabelText(/^location$/i)).toHaveValue('Bengaluru')
    expect(screen.getByLabelText(/salary \/ stipend/i)).toHaveValue('INR 30,000/month')
    expect(screen.getByLabelText(/job description/i)).toHaveValue(
      'Software Engineer Intern at Verified Cloud Pvt Ltd in Bengaluru. Build FastAPI backend services and unit tests. Never pay any fee.',
    )
    expect(screen.getByText(/optional manual edit/i)).toBeInTheDocument()

    // Click Analyse Posting immediately without typing description
    await user.click(screen.getByRole('button', { name: /analyse posting/i }))
    await waitFor(() => {
      expect(createAnalysis).toHaveBeenCalledTimes(1)
      expect(createAnalysis).toHaveBeenCalledWith(
        expect.objectContaining({
          posting_type: 'internship',
          job_title: 'Software Engineer Intern',
          company_name: 'Verified Cloud Pvt Ltd',
          location: 'Bengaluru',
          salary_text: 'INR 30,000/month',
          extracted_text:
            'Software Engineer Intern at Verified Cloud Pvt Ltd in Bengaluru. Build FastAPI backend services and unit tests. Never pay any fee.',
        }),
      )
      expect(mockNavigate).toHaveBeenCalledWith('/analyses/an-pdf-genuine', expect.any(Object))
    })
  })

  it('handles fraudulent offer PDF upload and scanned/empty PDF fallback cleanly', async () => {
    const user = userEvent.setup()

    // 1. Fraudulent offer PDF allows immediate editable review + submission
    extractPostingDocument.mockResolvedValueOnce({
      file_name: 'fraud_offer.pdf',
      file_type: 'pdf',
      extraction_status: 'completed',
      extraction_note: 'Extracted 150 characters from PDF.',
      extracted_text:
        'Urgent Remote Data Entry. Direct offer with no interview. Pay Rs 1999 registration fee via UPI and send Aadhaar on WhatsApp.',
      extracted_fields: {
        posting_type: 'job',
        job_title: 'Remote Data Entry',
        company_name: 'QuickCash Global',
        location: 'Remote',
        salary_text: 'Rs. 50,000/month',
      },
    })
    createAnalysis.mockResolvedValueOnce({
      id: 'an-pdf-fraud',
      posting_type: 'job',
      job_title: 'Remote Data Entry',
      risk_level: 'high',
      saved_to_history: true,
    })

    const { container } = renderAnalyze()
    await user.click(screen.getByRole('tab', { name: /offer \/ document upload/i }))
    const fileInput = container.querySelector('input[type="file"]')

    const fraudFile = new File(['%PDF-1.4 fraud'], 'fraud_offer.pdf', { type: 'application/pdf' })
    await user.upload(fileInput, fraudFile)
    expect(await screen.findByText(/pdf uploaded and text extracted successfully/i)).toBeInTheDocument()

    // Allow user to edit an extracted field before analysis
    const titleInput = screen.getByLabelText(/job title/i)
    await user.clear(titleInput)
    await user.type(titleInput, 'Remote Data Entry Executive')

    await user.click(screen.getByRole('button', { name: /analyse posting/i }))
    await waitFor(() => {
      expect(createAnalysis).toHaveBeenCalledWith(
        expect.objectContaining({
          job_title: 'Remote Data Entry Executive',
          description:
            'Urgent Remote Data Entry. Direct offer with no interview. Pay Rs 1999 registration fee via UPI and send Aadhaar on WhatsApp.',
        }),
      )
      expect(mockNavigate).toHaveBeenCalledWith('/analyses/an-pdf-fraud', expect.any(Object))
    })

    // 2. Scanned / empty PDF shows clear message and requires manual fallback before submission
    extractPostingDocument.mockResolvedValueOnce({
      file_name: 'scanned.pdf',
      file_type: 'pdf',
      extraction_status: 'scanned_or_empty',
      extraction_note:
        'No selectable text was found in this PDF (it may be scanned or image-based; OCR is not enabled).',
      extracted_text: null,
      extracted_fields: null,
    })

    await user.click(screen.getByRole('button', { name: /clear form/i }))
    const scannedFile = new File(['%PDF-1.4 blank'], 'scanned.pdf', { type: 'application/pdf' })
    await user.upload(fileInput, scannedFile)

    expect(await screen.findByText(/no selectable text was found in this pdf/i)).toBeInTheDocument()
    await user.type(screen.getByLabelText(/job title/i), 'Scanned Offer Fallback')
    await user.click(screen.getByRole('button', { name: /analyse posting/i }))
    expect(await screen.findByText(/description must be at least 30 characters/i)).toBeInTheDocument()
    expect(createAnalysis).toHaveBeenCalledTimes(1)
  })

  it('rejects invalid file types and oversized files client-side before upload', async () => {
    const user = userEvent.setup({ applyAccept: false })
    const { container } = renderAnalyze()

    await user.click(screen.getByRole('tab', { name: /offer \/ document upload/i }))
    const fileInput = container.querySelector('input[type="file"]')

    const badExt = new File(['MZ'], 'malware.exe', { type: 'application/octet-stream' })
    await user.upload(fileInput, badExt)
    expect(await screen.findByText(/unsupported file type/i)).toBeInTheDocument()

    const hugePdf = new File(['%PDF-1.4'], 'huge.pdf', { type: 'application/pdf' })
    Object.defineProperty(hugePdf, 'size', { value: 5 * 1024 * 1024 + 10 })
    await user.upload(fileInput, hugePdf)
    expect(await screen.findByText(/maximum allowed is 5 mb/i)).toBeInTheDocument()

    expect(extractPostingDocument).not.toHaveBeenCalled()
  })

  it('renders AnalysisDetailPage in compact mode by default when preference is compact and expands on click', async () => {
    const user = userEvent.setup()
    getAnalysis.mockResolvedValueOnce({
      id: 'an-2',
      posting_type: 'job',
      job_title: 'Data Analyst',
      company_name: 'Acme',
      description: 'Analyze SQL datasets and build BI dashboards for product teams.',
      ml_result: { label: 'legitimate', fake_probability: 0.14, model_version: 'v1' },
      risk_level: 'low',
      red_flags: [],
      explanation: { status: 'completed', summary: 'Looks normal.', recommendations: ['Verify URL'] },
      feedback: null,
      saved_to_history: true,
      created_at: '2026-12-08T00:00:00Z',
    })

    const compactSettings = {
      ...DEFAULT_SETTINGS,
      job_detection_preferences: {
        ...DEFAULT_SETTINGS.job_detection_preferences,
        default_risk_display: 'compact',
      },
    }

    render(
      <UserDataContext.Provider value={{ settings: compactSettings }}>
        <MemoryRouter initialEntries={['/analyses/an-2']}>
          <Routes>
            <Route path="/analyses/:id" element={<AnalysisDetailPage />} />
          </Routes>
        </MemoryRouter>
      </UserDataContext.Provider>,
    )

    expect(await screen.findByText('Data Analyst')).toBeInTheDocument()
    expect(screen.getByText(/compact display mode:/i)).toBeInTheDocument()
    expect(screen.queryByText('Submitted posting snapshot')).not.toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: /show full breakdown/i }))
    expect(screen.getByText('Submitted posting snapshot')).toBeInTheDocument()
  })

  it('collects optional 9 additional ML fields, preserves values when collapsed, and submits exact backend property names', async () => {
    const user = userEvent.setup()
    createAnalysis.mockResolvedValueOnce({
      id: 'an-13',
      posting_type: 'job',
      job_title: 'Security Engineer',
      saved_to_history: true,
    })

    renderAnalyze()

    // Collapsible starts closed
    const toggle = screen.getByRole('button', { name: /additional job details \(optional\)/i })
    expect(toggle).toHaveAttribute('aria-expanded', 'false')
    expect(screen.queryByLabelText(/company profile/i)).not.toBeInTheDocument()

    // Expand and fill all 9 optional fields + company_name separately
    await user.click(toggle)
    expect(toggle).toHaveAttribute('aria-expanded', 'true')

    await user.type(screen.getByLabelText(/job title/i), 'Security Engineer')
    await user.type(screen.getByLabelText(/company name/i), 'Acme Corp')
    await user.type(
      screen.getByLabelText(/job description/i),
      'Build authentication safeguards, review backend APIs, and write automated security tests.',
    )

    await user.type(screen.getByLabelText(/company profile/i), 'Independent SaaS security firm.')
    await user.type(screen.getByLabelText(/^requirements$/i), 'Python and FastAPI expertise.')
    await user.type(screen.getByLabelText(/^benefits$/i), 'Health insurance and flexible hours.')
    await user.type(screen.getByLabelText(/^department$/i), 'Platform Security')
    await user.type(screen.getByLabelText(/^industry$/i), 'Information Technology')
    await user.type(screen.getByLabelText(/^function$/i), 'Engineering')
    await user.type(screen.getByLabelText(/^employment type$/i), 'Full-time')
    await user.type(screen.getByLabelText(/^required education$/i), "Bachelor's Degree")
    await user.type(screen.getByLabelText(/^required experience$/i), 'Entry level')

    // Collapse the section — entered values must remain intact for submission and re-expansion
    await user.click(toggle)
    expect(toggle).toHaveAttribute('aria-expanded', 'false')
    expect(screen.queryByLabelText(/company profile/i)).not.toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: /analyse posting/i }))

    await waitFor(() => {
      expect(createAnalysis).toHaveBeenCalledWith(
        expect.objectContaining({
          job_title: 'Security Engineer',
          company_name: 'Acme Corp',
          company_profile: 'Independent SaaS security firm.',
          requirements: 'Python and FastAPI expertise.',
          benefits: 'Health insurance and flexible hours.',
          department: 'Platform Security',
          industry: 'Information Technology',
          function: 'Engineering',
          employment_type: 'Full-time',
          required_education: "Bachelor's Degree",
          required_experience: 'Entry level',
        }),
      )
    })
  })

  it('displays ML risk score with uncalibrated disclaimer and falls back from ml_risk_score to fake_probability', async () => {
    getAnalysis
      .mockResolvedValueOnce({
        id: 'an-new',
        posting_type: 'job',
        job_title: 'Cloud Intern',
        description: 'Build reliable APIs and tests for cloud platform services.',
        ml_result: {
          label: 'fake',
          fake_probability: 0.78,
          ml_risk_score: 0.78,
          is_calibrated_probability: false,
          model_version: 'v1',
        },
        risk_level: 'high',
        red_flags: [],
        explanation: { status: 'completed', summary: 'Risk summary.', recommendations: [] },
        feedback: null,
        saved_to_history: true,
        created_at: '2026-12-08T00:00:00Z',
      })
      .mockResolvedValueOnce({
        id: 'an-legacy',
        posting_type: 'job',
        job_title: 'Legacy Role',
        description: 'Older saved analysis without ml_risk_score property.',
        ml_result: {
          label: 'legitimate',
          fake_probability: 0.19,
          model_version: 'v1',
        },
        risk_level: 'low',
        red_flags: [],
        explanation: { status: 'completed', summary: 'Looks normal.', recommendations: [] },
        feedback: null,
        saved_to_history: true,
        created_at: '2026-12-08T00:00:00Z',
      })

    const { unmount } = render(
      <UserDataContext.Provider value={{ settings: DEFAULT_SETTINGS }}>
        <MemoryRouter initialEntries={['/analyses/an-new']}>
          <Routes>
            <Route path="/analyses/:id" element={<AnalysisDetailPage />} />
          </Routes>
        </MemoryRouter>
      </UserDataContext.Provider>,
    )

    expect(await screen.findByText('Cloud Intern')).toBeInTheDocument()
    expect(screen.getByText('ML risk score')).toBeInTheDocument()
    expect(screen.getByText('78%')).toBeInTheDocument()
    expect(
      screen.getByText(/uncalibrated svm decision-margin score, not a statistical fraud probability/i),
    ).toBeInTheDocument()
    expect(screen.queryByText(/^fraud probability$/i)).toBeNull()
    expect(screen.queryByText(/risk score meter \(ml probability\)/i)).toBeNull()
    expect(screen.getByRole('progressbar', { name: /ml risk score percentage/i })).toHaveAttribute(
      'aria-valuenow',
      '78',
    )
    unmount()

    render(
      <UserDataContext.Provider value={{ settings: DEFAULT_SETTINGS }}>
        <MemoryRouter initialEntries={['/analyses/an-legacy']}>
          <Routes>
            <Route path="/analyses/:id" element={<AnalysisDetailPage />} />
          </Routes>
        </MemoryRouter>
      </UserDataContext.Provider>,
    )

    expect(await screen.findByText('Legacy Role')).toBeInTheDocument()
    expect(screen.getByText('19%')).toBeInTheDocument()
  })
})
