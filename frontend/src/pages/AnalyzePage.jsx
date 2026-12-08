import { useEffect, useId, useState } from 'react'
import {
  Briefcase,
  ChevronDown,
  ChevronUp,
  FileText,
  FileUp,
  GraduationCap,
  Info,
  Link2,
  Mail,
  MapPin,
  Phone,
  ScanSearch,
  ShieldAlert,
  Sparkles,
} from 'lucide-react'
import { Link, useNavigate } from 'react-router-dom'
import Alert from '../components/Alert'
import FormField from '../components/FormField'
import SubmitButton from '../components/SubmitButton'
import { Badge, Card, CardContent, CardDescription, CardHeader, CardTitle } from '../components/ui'
import { useOptionalUserData } from '../context/UserDataContext'
import { ApiError } from '../services/api'
import { createAnalysis, extractPostingDocument } from '../services/analyses'
import { updateSettings } from '../services/settings'
import { getApiErrorMessage } from '../utils/apiErrors'
import { formatFileSize } from '../utils/resumeFile'
import { validateEmail } from '../utils/validation'

const INITIAL_FORM = {
  posting_type: 'job',
  job_title: '',
  company_name: '',
  company_profile: '',
  location: '',
  salary_text: '',
  contact_email: '',
  contact_phone: '',
  posting_url: '',
  description: '',
  requirements: '',
  benefits: '',
  department: '',
  industry: '',
  function: '',
  employment_type: '',
  required_education: '',
  required_experience: '',
}

const PDF_MAX_BYTES = 5 * 1024 * 1024
const MIN_DESCRIPTION_CHARS = 30
const MAX_DESCRIPTION_CHARS = 10000

function isValidHttpUrl(value) {
  try {
    const parsed = new URL(value)
    return parsed.protocol === 'http:' || parsed.protocol === 'https:'
  } catch {
    return false
  }
}

function titleFromFilename(fileName) {
  if (!fileName || typeof fileName !== 'string') return ''
  const base = fileName.replace(/\.[^/.]+$/, '').replace(/[_-]+/g, ' ').replace(/\s+/g, ' ').trim()
  return base.length >= 3 ? base.slice(0, 200) : 'Uploaded Posting Document'
}

function extractFallbackFields(text, fileName) {
  if (!text || !text.trim()) return {}
  const normalized = text.replace(/\r\n/g, '\n').trim()
  const matchFirst = (regex, maxLen) => {
    const m = normalized.match(regex)
    const raw = m?.[1]?.replace(/\s+/g, ' ').trim()
    return raw && raw.length >= 2 ? raw.slice(0, maxLen) : ''
  }

  const job_title =
    matchFirst(/^(?:job\s*title|role|position(?:\s*title)?|designation|internship\s*role)\s*[:\-]\s*([^\n]+)$/im, 200) ||
    titleFromFilename(fileName)
  const company_name = matchFirst(/^(?:company(?:\s*name)?|organization|employer)\s*[:\-]\s*([^\n]+)$/im, 200)
  const location = matchFirst(/^(?:work\s*location|job\s*location|office\s*location|location|work\s*mode)\s*[:\-]\s*([^\n]+)$/im, 200)
  const salary_text =
    matchFirst(/^(?:salary(?:\s*range)?|monthly\s*stipend|stipend|compensation|package|ctc|pay)\s*[:\-]\s*([^\n]+)$/im, 100) ||
    matchFirst(/((?:₹|Rs\.?|INR|\$|USD)\s?\d[\d,]*(?:\s*(?:-|to|–)\s*(?:₹|Rs\.?|INR|\$|USD)?\s?\d[\d,]*)?(?:\s*(?:per\s*(?:month|annum|year)|\/\s*(?:month|mo|year|yr)|LPA|CTC))?)/i, 100)
  const posting_type = /\b(?:intern|internship|stipend)\b/i.test(`${job_title}\n${normalized.slice(0, 400)}`)
    ? 'internship'
    : 'job'

  return { posting_type, job_title, company_name, location, salary_text }
}

function validateForm(form, extractedDoc) {
  const errors = {}
  const title = form.job_title.trim()
  const manualDescription = form.description.trim()
  const extractedDescription = extractedDoc?.extractedText?.trim() || ''
  const effectiveDescription = manualDescription || extractedDescription
  const company = form.company_name.trim()
  const location = form.location.trim()
  const salary = form.salary_text.trim()
  const email = form.contact_email.trim()
  const phone = form.contact_phone.trim()
  const url = form.posting_url.trim()

  if (title.length < 3) errors.job_title = 'Job title must be at least 3 characters.'
  else if (title.length > 200) errors.job_title = 'Job title must be at most 200 characters.'

  if (company.length > 200) errors.company_name = 'Company name must be at most 200 characters.'
  if (location.length > 200) errors.location = 'Location must be at most 200 characters.'
  if (salary.length > 100) errors.salary_text = 'Salary text must be at most 100 characters.'

  if (email) {
    const emailErr = validateEmail(email)
    if (emailErr) errors.contact_email = emailErr
  }

  if (phone.length > 30) errors.contact_phone = 'Contact phone must be at most 30 characters.'

  if (url) {
    if (url.length > 2048) errors.posting_url = 'URL must be at most 2048 characters.'
    else if (!isValidHttpUrl(url)) {
      errors.posting_url = 'Enter a valid http:// or https:// URL.'
    }
  }

  if (effectiveDescription.length < MIN_DESCRIPTION_CHARS) {
    errors.description = extractedDoc?.fileName
      ? 'Extracted text is shorter than 30 characters. Enter or expand the job description manually (at least 30 characters).'
      : 'Description must be at least 30 characters (or upload a PDF with selectable text).'
  } else if (effectiveDescription.length > MAX_DESCRIPTION_CHARS) {
    errors.description = 'Description must be at most 10,000 characters.'
  }

  return errors
}

function toOptional(value) {
  const cleaned = value.trim()
  return cleaned ? cleaned : null
}

export default function AnalyzePage() {
  const navigate = useNavigate()
  const userData = useOptionalUserData()
  const descId = useId()
  const pdfInputId = useId()
  const companyProfileId = useId()
  const requirementsId = useId()
  const benefitsId = useId()

  const syncedAutoSave = userData?.settings?.job_detection_preferences?.auto_save_history ?? true
  const syncedRiskDisplay =
    userData?.settings?.job_detection_preferences?.default_risk_display ?? 'detailed'

  const [autoSaveHistory, setAutoSaveHistory] = useState(syncedAutoSave)
  const [defaultRiskDisplay, setDefaultRiskDisplay] = useState(syncedRiskDisplay)
  const [savingPrefs, setSavingPrefs] = useState(false)
  const [prefError, setPrefError] = useState(null)

  useEffect(() => {
    setAutoSaveHistory(syncedAutoSave)
  }, [syncedAutoSave])

  useEffect(() => {
    setDefaultRiskDisplay(syncedRiskDisplay)
  }, [syncedRiskDisplay])

  const [inputMode, setInputMode] = useState('manual') // 'manual' | 'url' | 'pdf'
  const [additionalDetailsOpen, setAdditionalDetailsOpen] = useState(false)
  const [form, setForm] = useState(INITIAL_FORM)
  const [errors, setErrors] = useState({})
  const [submitError, setSubmitError] = useState(null)
  const [submitting, setSubmitting] = useState(false)

  const [selectedDoc, setSelectedDoc] = useState(null)
  const [extractingDoc, setExtractingDoc] = useState(false)
  const [uploadProgress, setUploadProgress] = useState(0)
  const [extractedDoc, setExtractedDoc] = useState(null) // { fileName, fileType, extractedText }
  const [autoFilledFields, setAutoFilledFields] = useState([])
  const [docNotice, setDocNotice] = useState(null)
  const [docError, setDocError] = useState(null)

  async function updateWorkspacePreference(patch) {
    setPrefError(null)
    const prevDisplay = defaultRiskDisplay
    const prevSave = autoSaveHistory
    if ('default_risk_display' in patch) setDefaultRiskDisplay(patch.default_risk_display)
    if ('auto_save_history' in patch) setAutoSaveHistory(patch.auto_save_history)
    setSavingPrefs(true)
    try {
      const updated = userData?.saveSettings
        ? await userData.saveSettings({ job_detection_preferences: patch })
        : await updateSettings({ job_detection_preferences: patch })
      const nextPrefs = updated?.job_detection_preferences
      if (nextPrefs) {
        if (typeof nextPrefs.auto_save_history === 'boolean') {
          setAutoSaveHistory(nextPrefs.auto_save_history)
        }
        if (nextPrefs.default_risk_display) {
          setDefaultRiskDisplay(nextPrefs.default_risk_display)
        }
      }
    } catch (err) {
      setDefaultRiskDisplay(prevDisplay)
      setAutoSaveHistory(prevSave)
      setPrefError(getApiErrorMessage(err))
    } finally {
      setSavingPrefs(false)
    }
  }

  function updateField(field) {
    return (event) => {
      const value = event.target.value
      setForm((prev) => ({ ...prev, [field]: value }))
      setSubmitError(null)
      setErrors((prev) => ({ ...prev, [field]: null }))
    }
  }

  function applyExtractedPosting(extractedText, backendFields, fileName, fileType) {
    const trimmedText = (extractedText || '').trim().slice(0, MAX_DESCRIPTION_CHARS)
    const fallback = extractFallbackFields(trimmedText, fileName)
    const candidates = {
      posting_type: backendFields?.posting_type || fallback.posting_type || null,
      job_title: backendFields?.job_title || fallback.job_title || titleFromFilename(fileName),
      company_name: backendFields?.company_name || fallback.company_name || '',
      location: backendFields?.location || fallback.location || '',
      salary_text: backendFields?.salary_text || fallback.salary_text || '',
      contact_email: backendFields?.contact_email || '',
      contact_phone: backendFields?.contact_phone || '',
      posting_url: backendFields?.posting_url || '',
    }

    const updatedLabels = []
    const nextAutoKeys = new Set()

    setForm((prev) => {
      const next = { ...prev, description: trimmedText }
      nextAutoKeys.add('description')

      const fieldSpecs = [
        ['job_title', 'Job Title'],
        ['company_name', 'Company Name'],
        ['location', 'Location'],
        ['salary_text', 'Salary / Stipend'],
        ['contact_email', 'Contact Email'],
        ['contact_phone', 'Contact Phone'],
        ['posting_url', 'Posting URL'],
      ]
      for (const [key, label] of fieldSpecs) {
        const val = candidates[key]
        const canOverwrite = !prev[key].trim() || autoFilledFields.includes(key)
        if (val && canOverwrite) {
          next[key] = val
          updatedLabels.push(label)
          nextAutoKeys.add(key)
        }
      }
      if (candidates.posting_type && (!autoFilledFields.length || autoFilledFields.includes('posting_type'))) {
        next.posting_type = candidates.posting_type
        nextAutoKeys.add('posting_type')
      }
      return next
    })

    setAutoFilledFields([...nextAutoKeys])
    setErrors((prev) => ({
      ...prev,
      description: null,
      job_title: null,
      company_name: null,
      location: null,
      salary_text: null,
    }))
    setExtractedDoc({ fileName, fileType, extractedText: trimmedText })

    const populatedSuffix =
      updatedLabels.length > 0
        ? ` Auto-populated: ${updatedLabels.join(', ')} (editable below).`
        : ' You can review or edit the extracted details below before clicking Analyse Posting.'

    if (trimmedText.length < MIN_DESCRIPTION_CHARS) {
      setDocNotice(null)
      setDocError(
        `${fileType === 'pdf' ? 'PDF' : 'Document'} text was extracted, but only ${trimmedText.length} characters were found. Add more details manually below (minimum 30 characters).`,
      )
      return
    }

    const docLabel = fileType === 'pdf' ? 'PDF' : fileType === 'docx' ? 'DOCX' : 'Document'
    setDocNotice(
      `${docLabel} uploaded and text extracted successfully (${trimmedText.length.toLocaleString()} characters).${populatedSuffix}`,
    )
  }

  async function handleDocPicked(event) {
    const file = event.target.files?.[0]
    event.target.value = ''
    setDocError(null)
    setDocNotice(null)
    setExtractedDoc(null)
    setUploadProgress(0)
    if (!file) return

    const lower = file.name.toLowerCase()
    if (!lower.endsWith('.pdf') && !lower.endsWith('.docx') && !lower.endsWith('.txt')) {
      setSelectedDoc(null)
      setDocError('Unsupported file type. Choose a PDF, DOCX, or plain text (.txt) file.')
      return
    }
    if (file.size === 0) {
      setSelectedDoc(null)
      setDocError('The selected file is empty.')
      return
    }
    if (file.size > PDF_MAX_BYTES) {
      setSelectedDoc(null)
      setDocError(`File is too large (${formatFileSize(file.size)}). Maximum allowed is 5 MB.`)
      return
    }

    setSelectedDoc(file)

    if (lower.endsWith('.txt')) {
      const content = await file.text()
      const trimmed = content.trim().slice(0, MAX_DESCRIPTION_CHARS)
      if (!trimmed) {
        setDocError('No readable text was found in this text file. Enter the job description manually below.')
        return
      }
      setUploadProgress(100)
      applyExtractedPosting(trimmed, null, file.name, 'txt')
      return
    }

    setExtractingDoc(true)
    setUploadProgress(10)
    try {
      const result = await extractPostingDocument(file, {
        onProgress: (pct) => setUploadProgress(pct),
      })
      setUploadProgress(100)
      if (result?.extracted_text) {
        applyExtractedPosting(
          result.extracted_text,
          result.extracted_fields,
          result.file_name || file.name,
          result.file_type || (lower.endsWith('.pdf') ? 'pdf' : 'docx'),
        )
      } else {
        setDocError(
          result?.extraction_note ||
            'Text could not be extracted from this PDF (it may be scanned or image-only). Please enter the job description manually below.',
        )
      }
    } catch (err) {
      setUploadProgress(0)
      setDocError(getApiErrorMessage(err))
    } finally {
      setExtractingDoc(false)
    }
  }

  function handleClearUploadedDoc() {
    setSelectedDoc(null)
    setExtractedDoc(null)
    setAutoFilledFields([])
    setUploadProgress(0)
    setDocNotice(null)
    setDocError(null)
  }

  async function handleSubmit(event) {
    event.preventDefault()
    if (submitting || extractingDoc) return

    const nextErrors = validateForm(form, extractedDoc)
    setErrors(nextErrors)
    if (Object.keys(nextErrors).length > 0) return

    setSubmitError(null)
    setSubmitting(true)

    const effectiveDescription =
      form.description.trim() || extractedDoc?.extractedText?.trim() || ''

    const payload = {
      posting_type: form.posting_type,
      job_title: form.job_title.trim(),
      company_name: toOptional(form.company_name),
      company_profile: toOptional(form.company_profile),
      location: toOptional(form.location),
      salary_text: toOptional(form.salary_text),
      contact_email: toOptional(form.contact_email),
      contact_phone: toOptional(form.contact_phone),
      posting_url: toOptional(form.posting_url),
      description: effectiveDescription,
      ...(extractedDoc?.extractedText ? { extracted_text: extractedDoc.extractedText } : {}),
      requirements: toOptional(form.requirements),
      benefits: toOptional(form.benefits),
      department: toOptional(form.department),
      industry: toOptional(form.industry),
      function: toOptional(form.function),
      employment_type: toOptional(form.employment_type),
      required_education: toOptional(form.required_education),
      required_experience: toOptional(form.required_experience),
      save_to_history: autoSaveHistory,
    }

    try {
      const result = await createAnalysis(payload)
      navigate(`/analyses/${result.id}`, { state: { analysis: result } })
    } catch (error) {
      if (error instanceof ApiError && error.status === 422 && Array.isArray(error.details)) {
        const fieldErrors = {}
        const other = []
        error.details.forEach(({ field, message }) => {
          if (field in INITIAL_FORM) fieldErrors[field] = message
          else other.push(message)
        })
        setErrors(fieldErrors)
        if (other.length > 0 || Object.keys(fieldErrors).length === 0) {
          setSubmitError(other.join(' ') || getApiErrorMessage(error))
        }
      } else if (error instanceof ApiError && error.code === 'MODEL_UNAVAILABLE') {
        setSubmitError(
          'The ML model is not loaded on the backend yet (503 MODEL_UNAVAILABLE). Ensure the trained model artifacts are placed in ml_models/ and restart the API.',
        )
      } else {
        setSubmitError(getApiErrorMessage(error))
      }
    } finally {
      setSubmitting(false)
    }
  }

  const hasExtractedDocText = Boolean(
    extractedDoc?.extractedText && extractedDoc.extractedText.trim().length >= MIN_DESCRIPTION_CHARS,
  )
  const descriptionLength = form.description.trim().length

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-slate-900">
            Analyse a Job or Internship
          </h1>
          <p className="mt-1 text-sm text-slate-500">
            Submit posting details, recruiter contact info, or a listing URL to evaluate fraud risk.
          </p>
        </div>
        <Badge variant="teal" dot>
          Linear SVM + Rule Engine
        </Badge>
      </div>

      {/* Input mode selector */}
      <div className="grid gap-3 sm:grid-cols-3" role="tablist" aria-label="Input focus mode">
        {[
          {
            id: 'manual',
            label: 'Manual Job Details',
            desc: 'Role, pay & description',
            icon: FileText,
          },
          {
            id: 'url',
            label: 'Job URL & Contact',
            desc: 'Listing link, email & phone',
            icon: Link2,
          },
          {
            id: 'pdf',
            label: 'Offer / Document Upload',
            desc: 'Extract text from PDF, DOCX, or .txt',
            icon: FileUp,
          },
        ].map((tab) => {
          const Icon = tab.icon
          const active = inputMode === tab.id
          return (
            <button
              key={tab.id}
              type="button"
              role="tab"
              aria-selected={active}
              onClick={() => setInputMode(tab.id)}
              className={`flex items-start gap-3 rounded-2xl border p-4 text-left transition focus:outline-none focus-visible:ring-2 focus-visible:ring-brand-500 ${
                active
                  ? 'border-brand-600 bg-brand-50/70 shadow-xs'
                  : 'border-slate-200/80 bg-white hover:border-slate-300'
              }`}
            >
              <div
                className={`flex h-9 w-9 shrink-0 items-center justify-center rounded-xl ${
                  active ? 'bg-brand-600 text-white' : 'bg-slate-100 text-slate-600'
                }`}
              >
                <Icon className="h-4 w-4" aria-hidden="true" />
              </div>
              <div>
                <p className={`text-sm font-semibold ${active ? 'text-brand-700' : 'text-slate-900'}`}>
                  {tab.label}
                </p>
                <p className="mt-0.5 text-xs text-slate-500">{tab.desc}</p>
              </div>
            </button>
          )
        })}
      </div>

      <div className="grid gap-6 lg:grid-cols-12">
        {/* Main submission form */}
        <form onSubmit={handleSubmit} noValidate className="space-y-6 lg:col-span-8">
          {submitError && <Alert variant="error">{submitError}</Alert>}

          {inputMode === 'pdf' && (
            <Card>
              <CardHeader>
                <CardTitle>Document / Offer Letter Attachment</CardTitle>
                <CardDescription>
                  Upload a PDF, DOCX, or plain text (.txt) job or offer document to extract its text
                  into the Job Description field.
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-4">
                <label
                  htmlFor={pdfInputId}
                  className="flex cursor-pointer flex-col items-center justify-center gap-2 rounded-xl border-2 border-dashed border-slate-300 bg-slate-50/60 px-4 py-7 text-center transition hover:border-brand-500 hover:bg-brand-50/40"
                >
                  <input
                    id={pdfInputId}
                    type="file"
                    accept=".pdf,application/pdf,.docx,application/vnd.openxmlformats-officedocument.wordprocessingml.document,.txt,text/plain"
                    onChange={handleDocPicked}
                    disabled={submitting || extractingDoc}
                    className="sr-only"
                  />
                  <FileUp className="h-7 w-7 text-brand-600" aria-hidden="true" />
                  <span className="text-sm font-medium text-slate-900">
                    <span className="text-brand-600">
                      {extractingDoc ? 'Extracting text…' : 'Choose a PDF, DOCX, or .txt file'}
                    </span>{' '}
                    (up to 5 MB)
                  </span>
                  <span className="text-xs text-slate-500">
                    {selectedDoc
                      ? `Selected: ${selectedDoc.name} (${formatFileSize(selectedDoc.size)})`
                      : 'Offer letters, job PDFs, DOCX postings, or saved text'}
                  </span>
                </label>

                {extractingDoc && (
                  <div className="space-y-1.5" aria-live="polite">
                    <div className="flex items-center justify-between text-xs font-medium text-slate-600">
                      <span>Uploading &amp; extracting document text…</span>
                      <span>{uploadProgress}%</span>
                    </div>
                    <div
                      role="progressbar"
                      aria-label="Document upload and extraction progress"
                      aria-valuenow={uploadProgress}
                      aria-valuemin={0}
                      aria-valuemax={100}
                      className="h-2 w-full overflow-hidden rounded-full bg-slate-200"
                    >
                      <div
                        className="h-full rounded-full bg-brand-600 transition-all duration-200"
                        style={{ width: `${uploadProgress}%` }}
                      />
                    </div>
                  </div>
                )}

                {selectedDoc && !extractingDoc && (
                  <div className="flex items-center justify-between gap-2 rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-xs text-slate-600">
                    <span className="truncate">
                      Attached: <strong className="text-slate-800">{selectedDoc.name}</strong> (
                      {formatFileSize(selectedDoc.size)})
                    </span>
                    <button
                      type="button"
                      onClick={handleClearUploadedDoc}
                      className="shrink-0 font-medium text-rose-600 hover:underline"
                    >
                      Remove file
                    </button>
                  </div>
                )}

                {docError && <Alert variant="error">{docError}</Alert>}
                {docNotice && <Alert variant="success">{docNotice}</Alert>}
              </CardContent>
            </Card>
          )}

          <Card>
            <CardHeader>
              <CardTitle>Posting Details</CardTitle>
              <CardDescription>
                Provide the core job or internship information exactly as shown in the listing.
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-5">
              {/* Posting type selector */}
              <div>
                <span className="block text-sm font-medium text-slate-700">Posting type</span>
                <div className="mt-2 grid grid-cols-2 gap-3">
                  {[
                    { value: 'job', label: 'Full-Time / Part-Time Job', icon: Briefcase },
                    { value: 'internship', label: 'Internship', icon: GraduationCap },
                  ].map((option) => {
                    const Icon = option.icon
                    const selected = form.posting_type === option.value
                    return (
                      <button
                        key={option.value}
                        type="button"
                        disabled={submitting}
                        onClick={() =>
                          setForm((prev) => ({ ...prev, posting_type: option.value }))
                        }
                        className={`flex items-center gap-2.5 rounded-xl border px-3.5 py-2.5 text-sm font-medium transition focus:outline-none focus-visible:ring-2 focus-visible:ring-brand-500 ${
                          selected
                            ? 'border-brand-600 bg-brand-50 text-brand-700 dark:text-blue-200'
                            : 'border-slate-300 bg-white text-slate-700 hover:bg-slate-50'
                        }`}
                      >
                        <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
                        <span>{option.label}</span>
                      </button>
                    )
                  })}
                </div>
              </div>

              <div className="grid gap-4 sm:grid-cols-2">
                <div className="sm:col-span-2">
                  <FormField
                    label="Job title *"
                    name="job_title"
                    placeholder="e.g., Data Entry Intern, Junior Software Engineer"
                    value={form.job_title}
                    onChange={updateField('job_title')}
                    error={errors.job_title}
                    disabled={submitting}
                  />
                </div>
                <FormField
                  label="Company name"
                  name="company_name"
                  placeholder="e.g., Acme Technologies Pvt Ltd"
                  value={form.company_name}
                  onChange={updateField('company_name')}
                  error={errors.company_name}
                  disabled={submitting}
                />
                <FormField
                  label="Location"
                  name="location"
                  placeholder="e.g., Remote, Bengaluru"
                  value={form.location}
                  onChange={updateField('location')}
                  error={errors.location}
                  disabled={submitting}
                />
                <div className="sm:col-span-2">
                  <FormField
                    label="Salary / stipend"
                    name="salary_text"
                    placeholder="e.g., ₹15,000/month or $60,000/year"
                    value={form.salary_text}
                    onChange={updateField('salary_text')}
                    error={errors.salary_text}
                    disabled={submitting}
                  />
                </div>
              </div>

              {/* Description */}
              <div>
                <div className="flex items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <label htmlFor={descId} className="block text-sm font-medium text-slate-700">
                      {hasExtractedDocText
                        ? 'Job description (auto-populated from document)'
                        : 'Job description *'}
                    </label>
                    {hasExtractedDocText && (
                      <Badge variant="teal">Optional manual edit</Badge>
                    )}
                  </div>
                  <span
                    className={`font-mono text-xs ${
                      descriptionLength < MIN_DESCRIPTION_CHARS && !hasExtractedDocText
                        ? 'text-slate-400'
                        : 'text-teal-700'
                    }`}
                  >
                    {descriptionLength} / 10,000 chars
                  </span>
                </div>
                <textarea
                  id={descId}
                  name="description"
                  rows={7}
                  value={form.description}
                  onChange={updateField('description')}
                  disabled={submitting}
                  placeholder={
                    hasExtractedDocText
                      ? 'Extracted text is shown here and can be edited before clicking Analyse Posting.'
                      : 'Paste the full job description, responsibilities, requirements, and any instructions from the recruiter (minimum 30 characters)…'
                  }
                  className={`mt-1.5 block w-full rounded-xl border bg-white px-3.5 py-2.5 text-sm text-slate-900 shadow-xs transition placeholder:text-slate-400 focus:outline-none focus:ring-2 disabled:cursor-not-allowed disabled:bg-slate-100 ${
                    errors.description
                      ? 'border-rose-400 focus:border-rose-500 focus:ring-rose-200'
                      : 'border-slate-300 focus:border-brand-600 focus:ring-brand-100'
                  }`}
                />
                {errors.description ? (
                  <p className="mt-1.5 text-sm text-rose-600">{errors.description}</p>
                ) : (
                  <p className="mt-1.5 text-xs text-slate-500">
                    {hasExtractedDocText
                      ? 'Manual description entry is optional because your uploaded PDF text is ready for analysis. Edit above if needed.'
                      : 'Include interview process, fee mentions, or payment instructions if present.'}
                  </p>
                )}
              </div>
            </CardContent>
          </Card>

          {/* Job URL & Recruiter Contact */}
          <Card>
            <CardHeader>
              <CardTitle>Job URL &amp; Recruiter Contact</CardTitle>
              <CardDescription>
                Optional fields checked by the deterministic rule engine for suspicious domains and
                unofficial contact channels.
              </CardDescription>
            </CardHeader>
            <CardContent className="grid gap-4 sm:grid-cols-2">
              <div className="sm:col-span-2">
                <FormField
                  label="Job posting URL"
                  type="url"
                  name="posting_url"
                  placeholder="https://company.com/careers/role"
                  value={form.posting_url}
                  onChange={updateField('posting_url')}
                  error={errors.posting_url}
                  hint="The URL is inspected for shortened or look-alike domains (not scraped)."
                  disabled={submitting}
                />
              </div>
              <FormField
                label="Contact email"
                type="email"
                name="contact_email"
                placeholder="recruiter@company.com"
                value={form.contact_email}
                onChange={updateField('contact_email')}
                error={errors.contact_email}
                disabled={submitting}
              />
              <FormField
                label="Contact phone / WhatsApp"
                name="contact_phone"
                placeholder="+91 98XXXXXXXX"
                value={form.contact_phone}
                onChange={updateField('contact_phone')}
                error={errors.contact_phone}
                disabled={submitting}
              />
            </CardContent>
          </Card>

          {/* Collapsible Additional Job Details (Optional — aligns with 13 ML training inputs) */}
          <Card>
            <CardHeader className="pb-4">
              <button
                type="button"
                aria-expanded={additionalDetailsOpen}
                onClick={() => setAdditionalDetailsOpen((open) => !open)}
                className="flex w-full items-center justify-between gap-3 text-left focus:outline-none focus-visible:ring-2 focus-visible:ring-brand-500 rounded-lg"
              >
                <div>
                  <CardTitle>Additional Job Details (Optional)</CardTitle>
                  <CardDescription className="mt-1">
                    Optional posting metadata (company profile, requirements, benefits, industry,
                    employment type) used to align ML screening with full listing structure.
                  </CardDescription>
                </div>
                <span className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border border-slate-200 bg-slate-50 text-slate-600">
                  {additionalDetailsOpen ? (
                    <ChevronUp className="h-4 w-4" aria-hidden="true" />
                  ) : (
                    <ChevronDown className="h-4 w-4" aria-hidden="true" />
                  )}
                </span>
              </button>
            </CardHeader>

            {additionalDetailsOpen && (
              <CardContent className="grid gap-4 border-t border-slate-100 pt-5 sm:grid-cols-2">
                <div className="sm:col-span-2">
                  <label
                    htmlFor={companyProfileId}
                    className="block text-sm font-medium text-slate-700"
                  >
                    Company profile
                  </label>
                  <textarea
                    id={companyProfileId}
                    name="company_profile"
                    rows={3}
                    maxLength={5000}
                    value={form.company_profile}
                    onChange={updateField('company_profile')}
                    disabled={submitting}
                    placeholder="About the employer, mission, or company background (distinct from company name)…"
                    className="mt-1.5 block w-full rounded-xl border border-slate-300 bg-white px-3.5 py-2.5 text-sm text-slate-900 shadow-xs transition placeholder:text-slate-400 focus:border-brand-600 focus:outline-none focus:ring-2 focus:ring-brand-100 disabled:cursor-not-allowed disabled:bg-slate-100"
                  />
                  {errors.company_profile && (
                    <p className="mt-1.5 text-sm text-rose-600">{errors.company_profile}</p>
                  )}
                </div>

                <div className="sm:col-span-2">
                  <label
                    htmlFor={requirementsId}
                    className="block text-sm font-medium text-slate-700"
                  >
                    Requirements
                  </label>
                  <textarea
                    id={requirementsId}
                    name="requirements"
                    rows={3}
                    maxLength={5000}
                    value={form.requirements}
                    onChange={updateField('requirements')}
                    disabled={submitting}
                    placeholder="Qualifications, required technical skills, or eligibility criteria…"
                    className="mt-1.5 block w-full rounded-xl border border-slate-300 bg-white px-3.5 py-2.5 text-sm text-slate-900 shadow-xs transition placeholder:text-slate-400 focus:border-brand-600 focus:outline-none focus:ring-2 focus:ring-brand-100 disabled:cursor-not-allowed disabled:bg-slate-100"
                  />
                  {errors.requirements && (
                    <p className="mt-1.5 text-sm text-rose-600">{errors.requirements}</p>
                  )}
                </div>

                <div className="sm:col-span-2">
                  <label htmlFor={benefitsId} className="block text-sm font-medium text-slate-700">
                    Benefits
                  </label>
                  <textarea
                    id={benefitsId}
                    name="benefits"
                    rows={2}
                    maxLength={5000}
                    value={form.benefits}
                    onChange={updateField('benefits')}
                    disabled={submitting}
                    placeholder="Health insurance, paid leave, mentoring, perks…"
                    className="mt-1.5 block w-full rounded-xl border border-slate-300 bg-white px-3.5 py-2.5 text-sm text-slate-900 shadow-xs transition placeholder:text-slate-400 focus:border-brand-600 focus:outline-none focus:ring-2 focus:ring-brand-100 disabled:cursor-not-allowed disabled:bg-slate-100"
                  />
                  {errors.benefits && (
                    <p className="mt-1.5 text-sm text-rose-600">{errors.benefits}</p>
                  )}
                </div>

                <FormField
                  label="Department"
                  name="department"
                  placeholder="e.g., Engineering, Finance"
                  value={form.department}
                  onChange={updateField('department')}
                  error={errors.department}
                  disabled={submitting}
                />
                <FormField
                  label="Industry"
                  name="industry"
                  placeholder="e.g., Information Technology"
                  value={form.industry}
                  onChange={updateField('industry')}
                  error={errors.industry}
                  disabled={submitting}
                />
                <FormField
                  label="Function"
                  name="function"
                  placeholder="e.g., Software Engineering"
                  value={form.function}
                  onChange={updateField('function')}
                  error={errors.function}
                  disabled={submitting}
                />
                <FormField
                  label="Employment type"
                  name="employment_type"
                  placeholder="e.g., Full-time, Part-time, Contract"
                  value={form.employment_type}
                  onChange={updateField('employment_type')}
                  error={errors.employment_type}
                  disabled={submitting}
                />
                <FormField
                  label="Required education"
                  name="required_education"
                  placeholder="e.g., Bachelor's Degree"
                  value={form.required_education}
                  onChange={updateField('required_education')}
                  error={errors.required_education}
                  disabled={submitting}
                />
                <FormField
                  label="Required experience"
                  name="required_experience"
                  placeholder="e.g., Entry level, Internship, 1-2 years"
                  value={form.required_experience}
                  onChange={updateField('required_experience')}
                  error={errors.required_experience}
                  disabled={submitting}
                />
              </CardContent>
            )}
          </Card>

          <div
            aria-label="Workspace preferences"
            className="rounded-2xl border border-slate-200/80 bg-white p-4 shadow-xs"
          >
            <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
              <div className="space-y-0.5">
                <p className="text-sm font-semibold text-slate-900">Workspace preferences</p>
                <p className="text-xs text-slate-500">
                  {defaultRiskDisplay === 'compact'
                    ? 'Compact view keeps the workspace streamlined and opens results with the quick verdict first.'
                    : 'Detailed view shows full guidance and opens results with ML breakdown, red flags, and explanations.'}{' '}
                  · History saving{' '}
                  <span className="font-semibold text-slate-700">
                    {autoSaveHistory ? 'enabled' : 'disabled'}
                  </span>
                  .{' '}
                  <Link to="/settings" className="font-medium text-brand-600 hover:underline">
                    Settings
                  </Link>
                </p>
              </div>

              <div className="flex flex-wrap items-center gap-2">
                <div
                  role="group"
                  aria-label="Risk display mode"
                  className="inline-flex rounded-xl border border-slate-200 bg-slate-50 p-0.5"
                >
                  {['detailed', 'compact'].map((mode) => {
                    const active = defaultRiskDisplay === mode
                    return (
                      <button
                        key={mode}
                        type="button"
                        disabled={savingPrefs || submitting}
                        aria-pressed={active}
                        onClick={() => updateWorkspacePreference({ default_risk_display: mode })}
                        className={`rounded-lg px-3 py-1.5 text-xs font-semibold capitalize transition ${
                          active
                            ? 'bg-white text-brand-700 shadow-xs'
                            : 'text-slate-600 hover:text-slate-900'
                        }`}
                      >
                        {mode}
                      </button>
                    )
                  })}
                </div>

                <button
                  type="button"
                  role="switch"
                  aria-checked={autoSaveHistory}
                  disabled={savingPrefs || submitting}
                  onClick={() => updateWorkspacePreference({ auto_save_history: !autoSaveHistory })}
                  className={`inline-flex items-center gap-2 rounded-xl border px-3 py-1.5 text-xs font-semibold transition ${
                    autoSaveHistory
                      ? 'border-teal-200 bg-teal-50 text-teal-800'
                      : 'border-slate-200 bg-slate-50 text-slate-600'
                  }`}
                >
                  <span>Save history: {autoSaveHistory ? 'On' : 'Off'}</span>
                </button>
              </div>
            </div>
            {prefError && (
              <div className="mt-3">
                <Alert variant="error">{prefError}</Alert>
              </div>
            )}
          </div>

          <div className="flex flex-col-reverse gap-3 sm:flex-row sm:items-center sm:justify-end">
            <button
              type="button"
              disabled={submitting}
              onClick={() => {
                setForm(INITIAL_FORM)
                setErrors({})
                setSubmitError(null)
                handleClearUploadedDoc()
              }}
              className="rounded-xl border border-slate-300 bg-white px-4 py-2.5 text-sm font-medium text-slate-700 transition hover:bg-slate-50 focus:outline-none focus-visible:ring-2 focus-visible:ring-brand-500 disabled:opacity-60"
            >
              Clear form
            </button>
            <div className="sm:w-56">
              <SubmitButton
                loading={submitting}
                disabled={submitting || extractingDoc}
                loadingLabel="Running ML & rule checks…"
              >
                <ScanSearch className="h-4 w-4" aria-hidden="true" />
                Analyse Posting
              </SubmitButton>
            </div>
          </div>
        </form>

        {/* Right info sidebar */}
        <aside className="space-y-4 lg:col-span-4">
          <Card>
            <CardHeader>
              <CardTitle>How evaluation works</CardTitle>
              <CardDescription>
                {defaultRiskDisplay === 'compact'
                  ? 'Compact mode: ML classifier + heuristics + summary.'
                  : 'Three independent layers assess each posting.'}
              </CardDescription>
            </CardHeader>
            {defaultRiskDisplay !== 'compact' && (
            <CardContent className="space-y-4 text-sm">
              <div className="flex items-start gap-3">
                <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-brand-50 text-brand-600">
                  <ScanSearch className="h-4 w-4" aria-hidden="true" />
                </div>
                <div>
                  <p className="font-semibold text-slate-900">1. Linear SVM + TF-IDF</p>
                  <p className="mt-0.5 text-xs leading-relaxed text-slate-500">
                    Predicts legitimate vs. fake classification and an uncalibrated SVM risk score
                    from text features (not a statistical fraud probability).
                  </p>
                </div>
              </div>

              <div className="flex items-start gap-3">
                <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-amber-50 text-amber-600">
                  <ShieldAlert className="h-4 w-4" aria-hidden="true" />
                </div>
                <div>
                  <p className="font-semibold text-slate-900">2. Red-Flag Rule Engine</p>
                  <p className="mt-0.5 text-xs leading-relaxed text-slate-500">
                    Checks for upfront fees, Aadhaar/OTP asks, free email domains, WhatsApp-only
                    recruiting, and suspicious URLs.
                  </p>
                </div>
              </div>

              <div className="flex items-start gap-3">
                <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-teal-50 text-teal-600">
                  <Sparkles className="h-4 w-4" aria-hidden="true" />
                </div>
                <div>
                  <p className="font-semibold text-slate-900">3. Explainable Recommendations</p>
                  <p className="mt-0.5 text-xs leading-relaxed text-slate-500">
                    Summarizes findings in plain language and lists verification precautions without
                    altering the ML verdict.
                  </p>
                </div>
              </div>
            </CardContent>
            )}
          </Card>

          {defaultRiskDisplay !== 'compact' && (
          <Card>
            <CardHeader>
              <CardTitle>Signals to include</CardTitle>
            </CardHeader>
            <CardContent className="space-y-2.5 text-xs text-slate-600">
              <p className="flex items-center gap-2">
                <Mail className="h-3.5 w-3.5 text-slate-400" aria-hidden="true" />
                Recruiter email domain (e.g. Gmail vs official domain)
              </p>
              <p className="flex items-center gap-2">
                <Phone className="h-3.5 w-3.5 text-slate-400" aria-hidden="true" />
                Telegram / WhatsApp-only interview instructions
              </p>
              <p className="flex items-center gap-2">
                <MapPin className="h-3.5 w-3.5 text-slate-400" aria-hidden="true" />
                Exact stipend/salary and training fee wording
              </p>
              <p className="flex items-center gap-2">
                <Info className="h-3.5 w-3.5 text-slate-400" aria-hidden="true" />
                Original job link or shortened URL
              </p>
            </CardContent>
          </Card>
          )}
        </aside>
      </div>
    </div>
  )
}
