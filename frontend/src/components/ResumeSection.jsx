import { useState } from 'react'
import { useOptionalUserData } from '../context/UserDataContext'
import { useResume } from '../hooks/useResume'
import { updateProfile } from '../services/profile'
import { getApiErrorMessage } from '../utils/apiErrors'
import { formatFileSize, validateResumeFile } from '../utils/resumeFile'
import Alert from './Alert'
import ResumeAutofillReview from './ResumeAutofillReview'
import ResumeDropzone from './ResumeDropzone'
import ResumeSkillsReview from './ResumeSkillsReview'
import Spinner from './Spinner'
import SubmitButton from './SubmitButton'
import { Badge, ConfirmDialog } from './ui'

const SECONDARY_BUTTON =
  'rounded-lg border border-gray-300 bg-white px-4 py-2 text-sm font-medium text-gray-700 hover:bg-gray-50 focus:outline-none focus:ring-2 focus:ring-brand-500 focus:ring-offset-2 disabled:cursor-not-allowed disabled:opacity-60'

const DANGER_BUTTON =
  'rounded-lg bg-red-600 px-4 py-2 text-sm font-semibold text-white hover:bg-red-700 focus:outline-none focus:ring-2 focus:ring-red-500 focus:ring-offset-2 disabled:cursor-not-allowed disabled:opacity-60'

function formatDate(value) {
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return null
  return date.toLocaleDateString(undefined, { year: 'numeric', month: 'short', day: 'numeric' })
}

function FileIcon() {
  return (
    <svg
      viewBox="0 0 24 24"
      className="h-6 w-6 shrink-0 text-brand-600"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8l-5-5Z" />
      <path d="M14 3v5h5" />
    </svg>
  )
}

function FileCard({ name, detail, badge, children }) {
  return (
    <div className="flex flex-wrap items-center gap-3 rounded-lg border border-gray-200 bg-gray-50 p-3">
      <FileIcon />
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-2">
          <p className="truncate text-sm font-medium text-gray-900" title={name}>
            {name}
          </p>
          {badge}
        </div>
        {detail && <p className="text-xs text-gray-500">{detail}</p>}
      </div>
      {children}
    </div>
  )
}

export default function ResumeSection({ profile = null, onProfileApplied = null } = {}) {
  const {
    status,
    resume,
    loadError,
    busy,
    uploadProgress = 0,
    reload,
    upload,
    download,
    remove,
  } = useResume()
  const userData = useOptionalUserData()
  const resumePrefs = userData?.settings?.resume_preferences
  const effectiveProfile = profile ?? userData?.profile ?? null

  const [selectedFile, setSelectedFile] = useState(null)
  const [fileError, setFileError] = useState(null)
  const [actionError, setActionError] = useState(null)
  const [notice, setNotice] = useState(null)
  const [replacing, setReplacing] = useState(false)
  const [confirmingRemove, setConfirmingRemove] = useState(false)
  const [reviewOpen, setReviewOpen] = useState(false)
  const [skillsOpen, setSkillsOpen] = useState(false)

  const unavailable = status === 'unavailable'
  const working = busy !== null
  const showDropzone = (status === 'ready' || unavailable) && (!resume || replacing)

  function handleFilesSelected(files) {
    setNotice(null)
    setActionError(null)
    if (files.length > 1) {
      setSelectedFile(null)
      setFileError('Please select only one file.')
      return
    }
    const problem = validateResumeFile(files[0])
    if (problem) {
      setSelectedFile(null)
      setFileError(problem)
      return
    }
    setFileError(null)
    setSelectedFile(files[0])
  }

  function clearSelection() {
    setSelectedFile(null)
    setFileError(null)
    setActionError(null)
  }

  function cancelReplace() {
    clearSelection()
    setReplacing(false)
  }

  async function handleUpload() {
    if (!selectedFile) return
    setActionError(null)
    setNotice(null)
    const result = await upload(selectedFile)
    if (result.ok) {
      setSelectedFile(null)
      setReplacing(false)
      setNotice('Your resume has been uploaded securely.')
      if (result.resume?.parsed_data) {
        setReviewOpen(true)
      }
    } else {
      setActionError(result.message)
    }
  }

  async function handleApplyAutofill(payload) {
    try {
      if (onProfileApplied) {
        await onProfileApplied(payload)
      } else {
        const updated = userData?.saveProfile
          ? await userData.saveProfile(payload)
          : await updateProfile(payload)
        userData?.setProfile?.(updated)
      }
      setReviewOpen(false)
      setActionError(null)
      setNotice('Selected resume details were applied to your profile.')
    } catch (error) {
      throw new Error(getApiErrorMessage(error))
    }
  }

  async function handleDownload() {
    setActionError(null)
    setNotice(null)
    const result = await download()
    if (!result.ok) {
      setActionError(result.message)
    }
  }

  async function handleRemove() {
    setActionError(null)
    setNotice(null)
    const result = await remove()
    setConfirmingRemove(false)
    if (result.ok) {
      setReviewOpen(false)
      setSkillsOpen(false)
      setNotice('Your resume has been removed.')
    } else setActionError(result.message)
  }

  const sizeValue = resume?.file_size ?? resume?.size_bytes
  const dateValue = resume?.uploaded_at ?? resume?.updated_at ?? resume?.created_at
  const showRedaction = resumePrefs?.include_redaction_reminders ?? true
  const preferredFormat = resumePrefs?.default_format || null
  const selectedExt = selectedFile?.name?.split('.').pop()?.toLowerCase() || null
  const formatMismatch = Boolean(preferredFormat && selectedExt && selectedExt !== preferredFormat)
  const storedFormatMismatch = Boolean(
    preferredFormat && resume?.file_type && resume.file_type.toLowerCase() !== preferredFormat,
  )

  return (
    <section
      aria-labelledby="resume-heading"
      className="mt-6 rounded-2xl border border-gray-200 bg-white p-6 shadow-sm"
    >
      <h2 id="resume-heading" className="text-base font-semibold text-gray-900">
        Resume
      </h2>
      <p className="mt-1 text-sm text-gray-600">
        {showRedaction
          ? 'Keep your resume with your profile. Remove Aadhaar, PAN, or bank details before uploading.'
          : 'Keep your resume with your profile.'}
      </p>
      {resumePrefs && (
        <p className="mt-1 text-xs text-slate-500">
          Preferred format: <span className="font-semibold uppercase">{resumePrefs.default_format}</span>
          {' · '}
          Visibility preference:{' '}
          <span className="font-semibold">
            {resumePrefs.default_visibility === 'recruiter_only'
              ? 'Recruiter-ready preference (private storage enforced)'
              : 'Private (authenticated owner only)'}
          </span>
        </p>
      )}

      <div className="mt-4 space-y-4">
        {notice && <Alert variant="success">{notice}</Alert>}
        {actionError && <Alert variant="error">{actionError}</Alert>}

        {status === 'loading' && (
          <div role="status" className="flex items-center gap-2 text-sm text-gray-600">
            <Spinner className="h-4 w-4 text-brand-600" />
            Loading your resume…
          </div>
        )}

        {status === 'error' && (
          <div className="space-y-3">
            <Alert variant="error">{loadError}</Alert>
            <button type="button" onClick={reload} className={SECONDARY_BUTTON}>
              Try again
            </button>
          </div>
        )}

        {/* Stored resume (ready state) */}
        {status === 'ready' && resume && (
          <div className="space-y-2.5">
            <FileCard
              name={resume.file_name || 'Your resume'}
              badge={
                resume.file_type ? (
                  <Badge variant="brand" className="uppercase">
                    {resume.file_type}
                  </Badge>
                ) : null
              }
              detail={[
                Number.isFinite(sizeValue) ? formatFileSize(sizeValue) : null,
                dateValue && formatDate(dateValue) ? `Uploaded ${formatDate(dateValue)}` : null,
                resume.extraction_status === 'completed' && resume.extracted_char_count > 0
                  ? `${resume.extracted_char_count.toLocaleString()} chars extracted`
                  : null,
              ]
                .filter(Boolean)
                .join(' · ')}
            >
              {!replacing && !confirmingRemove && (
                <div className="flex flex-wrap gap-2">
                  {resume.parsed_data && (
                    <button
                      type="button"
                      onClick={() => {
                        setNotice(null)
                        setActionError(null)
                        setReviewOpen((open) => !open)
                      }}
                      disabled={working}
                      className="rounded-lg border border-brand-200 bg-brand-50 px-4 py-2 text-sm font-medium text-brand-700 hover:bg-brand-100 focus:outline-none focus:ring-2 focus:ring-brand-500 focus:ring-offset-2 disabled:cursor-not-allowed disabled:opacity-60"
                    >
                      {reviewOpen ? 'Hide review' : 'Review & Autofill'}
                    </button>
                  )}
                  <button
                    type="button"
                    onClick={() => {
                      setNotice(null)
                      setActionError(null)
                      setSkillsOpen((open) => !open)
                    }}
                    disabled={working}
                    className="rounded-lg border border-teal-200 bg-teal-50 px-4 py-2 text-sm font-medium text-teal-800 hover:bg-teal-100 focus:outline-none focus:ring-2 focus:ring-teal-500 focus:ring-offset-2 disabled:cursor-not-allowed disabled:opacity-60"
                  >
                    {skillsOpen ? 'Hide skills' : 'Extract & Review Skills'}
                  </button>
                  <button
                    type="button"
                    onClick={handleDownload}
                    disabled={working}
                    className={SECONDARY_BUTTON}
                  >
                    {busy === 'downloading' ? 'Downloading…' : 'Download'}
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      setNotice(null)
                      setReplacing(true)
                    }}
                    disabled={working}
                    className={SECONDARY_BUTTON}
                  >
                    Replace
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      setNotice(null)
                      setActionError(null)
                      setConfirmingRemove(true)
                    }}
                    disabled={working}
                    className={SECONDARY_BUTTON}
                  >
                    Remove
                  </button>
                </div>
              )}
            </FileCard>

            {resume.extraction_status === 'scanned_or_empty' && resume.extraction_note && (
              <Alert variant="warning">{resume.extraction_note}</Alert>
            )}

            {showRedaction &&
              Array.isArray(resume.redaction_warnings) &&
              resume.redaction_warnings.length > 0 && (
                <Alert variant="warning">
                  <strong>Sensitive-info redaction reminder:</strong>{' '}
                  {resume.redaction_warnings.join(' ')}
                </Alert>
              )}

            {storedFormatMismatch && (
              <Alert variant="info">
                Your stored resume is <strong>{resume.file_type.toUpperCase()}</strong>, while your
                preferred default format in Settings is{' '}
                <strong>{preferredFormat.toUpperCase()}</strong>.
              </Alert>
            )}

            {reviewOpen && resume.parsed_data && !replacing && (
              <ResumeAutofillReview
                parsedData={resume.parsed_data}
                profile={effectiveProfile}
                onApplyToProfile={handleApplyAutofill}
                onClose={() => setReviewOpen(false)}
                highlightMissingSections={resumePrefs?.highlight_missing_sections ?? true}
              />
            )}

            {skillsOpen && !replacing && (
              <ResumeSkillsReview onApplyToProfile={handleApplyAutofill} />
            )}
          </div>
        )}

        {status === 'ready' && !resume && !replacing && (
          <p className="text-sm text-gray-600">You have not uploaded a resume yet.</p>
        )}

        <ConfirmDialog
          open={Boolean(confirmingRemove && resume)}
          onClose={() => setConfirmingRemove(false)}
          onConfirm={handleRemove}
          title="Delete your resume?"
          description="This permanently deletes your uploaded resume file and extracted details. Your profile fields will remain unchanged."
          confirmLabel="Delete Resume"
          busyLabel="Deleting…"
          variant="danger"
          busy={busy === 'deleting'}
        />

        {/* Picker + selected file */}
        {showDropzone && (
          <div className="space-y-3">
            <ResumeDropzone
              onFilesSelected={handleFilesSelected}
              disabled={working}
              invalid={Boolean(fileError)}
              preferredFormat={preferredFormat}
            />
            {fileError && (
              <p role="alert" className="text-sm text-red-600">
                {fileError}
              </p>
            )}

            {formatMismatch && !fileError && (
              <Alert variant="warning">
                Format preference notice: your default format is{' '}
                <strong>{preferredFormat.toUpperCase()}</strong>, and you selected a{' '}
                <strong>{selectedExt.toUpperCase()}</strong> file. You can still upload it or
                adjust your preference in Settings.
              </Alert>
            )}

            {selectedFile && (
              <FileCard name={selectedFile.name} detail={formatFileSize(selectedFile.size)}>
                <button
                  type="button"
                  onClick={clearSelection}
                  disabled={working}
                  className="text-sm font-medium text-gray-600 hover:text-gray-900 disabled:opacity-60"
                >
                  Clear
                </button>
              </FileCard>
            )}

            {busy === 'uploading' && (
              <div className="space-y-1">
                <div className="flex items-center justify-between text-xs font-medium text-slate-600">
                  <span>Uploading resume…</span>
                  <span>{uploadProgress}%</span>
                </div>
                <div
                  role="progressbar"
                  aria-valuenow={uploadProgress}
                  aria-valuemin={0}
                  aria-valuemax={100}
                  className="h-2 overflow-hidden rounded-full bg-slate-200"
                >
                  <div
                    className="h-full rounded-full bg-brand-600 transition-all"
                    style={{ width: `${uploadProgress}%` }}
                  />
                </div>
              </div>
            )}

            <div className="flex flex-col-reverse gap-3 sm:flex-row sm:justify-end">
              {replacing && (
                <button
                  type="button"
                  onClick={cancelReplace}
                  disabled={working}
                  className={SECONDARY_BUTTON}
                >
                  Cancel
                </button>
              )}
              <div className="sm:w-44">
                <SubmitButton
                  type="button"
                  onClick={handleUpload}
                  loading={busy === 'uploading'}
                  loadingLabel="Uploading…"
                  disabled={!selectedFile || working}
                >
                  Upload resume
                </SubmitButton>
              </div>
            </div>
          </div>
        )}
      </div>
    </section>
  )
}
