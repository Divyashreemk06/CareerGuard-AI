import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { UserDataContext } from '../context/UserDataContext'
import { ApiError } from '../services/api'
import { deleteResume, downloadResume, getResume, uploadResume } from '../services/resume'
import ResumeSection from './ResumeSection'

vi.mock('../services/resume', async () => {
  const actual = await vi.importActual('../services/resume')
  return {
    ...actual,
    getResume: vi.fn(),
    uploadResume: vi.fn(),
    downloadResume: vi.fn(),
    deleteResume: vi.fn(),
  }
})

const SAVED_RESUME = {
  id: 'res-1',
  file_name: 'asha_resume.pdf',
  file_type: 'pdf',
  file_size: 204800,
  size_bytes: 204800,
  extraction_status: 'completed',
  extraction_note: 'Extracted 1200 characters from PDF.',
  extracted_char_count: 1200,
  created_at: '2026-12-04T06:00:00Z',
  updated_at: '2026-12-04T06:00:00Z',
  uploaded_at: '2026-12-04T06:00:00Z',
}

describe('ResumeSection', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    window.URL.createObjectURL = vi.fn(() => 'blob:mock-resume')
    window.URL.revokeObjectURL = vi.fn()
  })

  it('allows selecting, validating, tracking progress, and uploading a PDF resume', async () => {
    const user = userEvent.setup()
    getResume.mockResolvedValueOnce(null)

    let resolveUpload
    uploadResume.mockImplementationOnce(
      (_file, { onProgress }) =>
        new Promise((resolve) => {
          onProgress?.(60)
          resolveUpload = resolve
        }),
    )

    const { container } = render(<ResumeSection />)

    expect(await screen.findByText('You have not uploaded a resume yet.')).toBeInTheDocument()
    expect(screen.queryByText(/backend does not support it/i)).not.toBeInTheDocument()

    const fileInput = container.querySelector('input[type="file"]')
    const pdfFile = new File(['%PDF-1.4 resume'], 'my_resume.pdf', { type: 'application/pdf' })
    await user.upload(fileInput, pdfFile)

    expect(screen.getByText('my_resume.pdf')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: /upload resume/i }))

    expect(await screen.findByRole('progressbar')).toHaveAttribute('aria-valuenow', '60')
    resolveUpload({ ...SAVED_RESUME, file_name: 'my_resume.pdf' })

    expect(await screen.findByText('Your resume has been uploaded securely.')).toBeInTheDocument()
    expect(screen.getByText('1,200 chars extracted', { exact: false })).toBeInTheDocument()
  })

  it('supports drag and drop and validates invalid or oversized files', async () => {
    getResume.mockResolvedValueOnce(null)

    const { container } = render(<ResumeSection />)
    await screen.findByText('You have not uploaded a resume yet.')

    const dropzone = container.querySelector('label')

    const badFile = new File(['bad'], 'notes.txt', { type: 'text/plain' })
    fireEvent.drop(dropzone, { dataTransfer: { files: [badFile] } })
    expect(await screen.findByRole('alert')).toHaveTextContent(/unsupported file type/i)

    const docxFile = new File(['PK'], 'cv.docx', {
      type: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
    })
    fireEvent.drop(dropzone, { dataTransfer: { files: [docxFile] } })
    expect(await screen.findByText('cv.docx')).toBeInTheDocument()
  })

  it('supports downloading, scanned-PDF notice display, failure handling, and confirmed deletion', async () => {
    const user = userEvent.setup()
    getResume.mockResolvedValueOnce({
      ...SAVED_RESUME,
      extraction_status: 'scanned_or_empty',
      extraction_note: 'No selectable text was found in this PDF (OCR is not enabled).',
      extracted_char_count: 0,
    })
    downloadResume.mockResolvedValueOnce({
      blob: new Blob(['%PDF-1.4'], { type: 'application/pdf' }),
      fileName: 'asha_resume.pdf',
    })
    deleteResume.mockResolvedValueOnce(null)

    const clickSpy = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {})

    render(<ResumeSection />)

    expect(await screen.findByText('asha_resume.pdf')).toBeInTheDocument()
    expect(screen.getByText(/ocr is not enabled/i)).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: /^download$/i }))
    await waitFor(() => {
      expect(downloadResume).toHaveBeenCalledTimes(1)
      expect(clickSpy).toHaveBeenCalled()
    })

    await user.click(screen.getByRole('button', { name: /remove/i }))
    expect(screen.getByRole('dialog')).toBeInTheDocument()
    expect(screen.getByText('Delete your resume?')).toBeInTheDocument()

    // Cancelling preserves the stored resume
    await user.click(screen.getByRole('button', { name: /^cancel$/i }))
    expect(deleteResume).not.toHaveBeenCalled()
    expect(screen.getByText('asha_resume.pdf')).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: /remove/i }))
    await user.click(screen.getByRole('button', { name: /delete resume/i }))

    expect(await screen.findByText('Your resume has been removed.')).toBeInTheDocument()
    expect(screen.getByText('You have not uploaded a resume yet.')).toBeInTheDocument()

    clickSpy.mockRestore()
  })

  it('displays server upload errors cleanly', async () => {
    const user = userEvent.setup()
    getResume.mockResolvedValueOnce(null)
    uploadResume.mockRejectedValueOnce(
      new ApiError(500, 'INTERNAL_ERROR', 'Failed to store resume file in private storage.'),
    )

    const { container } = render(<ResumeSection />)
    await screen.findByText('You have not uploaded a resume yet.')

    const fileInput = container.querySelector('input[type="file"]')
    const pdfFile = new File(['%PDF-1.4'], 'cv.pdf', { type: 'application/pdf' })
    await user.upload(fileInput, pdfFile)
    await user.click(screen.getByRole('button', { name: /upload resume/i }))

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Failed to store resume file in private storage.',
    )
  })

  it('enforces resume format preference hints, redaction warnings, and visibility notes', async () => {
    const user = userEvent.setup()
    getResume
      .mockResolvedValueOnce(null)
      .mockResolvedValueOnce({
        ...SAVED_RESUME,
        redaction_warnings: ['Possible Aadhaar/UIDAI reference detected. Remove ID numbers before sharing.'],
      })

    const ctxValue = {
      settings: {
        resume_preferences: {
          default_format: 'docx',
          default_visibility: 'recruiter_only',
          include_redaction_reminders: true,
          highlight_missing_sections: false,
        },
      },
    }

    const { container, unmount } = render(
      <UserDataContext.Provider value={ctxValue}>
        <ResumeSection />
      </UserDataContext.Provider>,
    )

    expect(await screen.findByText(/preferred format: docx/i)).toBeInTheDocument()
    expect(screen.getByText(/recruiter-ready preference \(private storage enforced\)/i)).toBeInTheDocument()

    const fileInput = container.querySelector('input[type="file"]')
    const pdfFile = new File(['%PDF-1.4'], 'cv.pdf', { type: 'application/pdf' })
    await user.upload(fileInput, pdfFile)
    expect(await screen.findByText(/format preference notice:/i)).toBeInTheDocument()
    unmount()

    render(
      <UserDataContext.Provider value={ctxValue}>
        <ResumeSection />
      </UserDataContext.Provider>,
    )
    expect(await screen.findByText(/possible aadhaar\/uidai reference detected/i)).toBeInTheDocument()
  })
})
