import { useEffect, useMemo, useState } from 'react'
import {
  Award,
  Briefcase,
  CheckCircle2,
  FolderGit2,
  GraduationCap,
  ShieldCheck,
  Sparkles,
  User,
  Wrench,
  X,
} from 'lucide-react'
import Alert from './Alert'
import SubmitButton from './SubmitButton'
import { Badge, ConfirmDialog } from './ui'

const SCALAR_FIELD_CONFIGS = [
  { key: 'full_name', profileKey: 'full_name', label: 'Full Name', type: 'text' },
  { key: 'phone_number', profileKey: 'phone_number', label: 'Phone Number', type: 'text' },
  { key: 'college_name', profileKey: 'college', label: 'College / University', type: 'text' },
  { key: 'degree', profileKey: 'degree', label: 'Degree', type: 'text' },
  { key: 'department', profileKey: 'department', label: 'Department / Branch', type: 'text' },
  { key: 'specialization', profileKey: 'specialization', label: 'Specialization', type: 'text' },
  { key: 'graduation_year', profileKey: 'graduation_year', label: 'Graduation Year', type: 'number' },
  { key: 'career_objective', profileKey: 'career_objective', label: 'Career Objective', type: 'textarea' },
  { key: 'linkedin_url', profileKey: 'linkedin_url', label: 'LinkedIn URL', type: 'url' },
  { key: 'github_url', profileKey: 'github_url', label: 'GitHub URL', type: 'url' },
  { key: 'portfolio_url', profileKey: 'portfolio_url', label: 'Portfolio URL', type: 'url' },
]

const LIST_FIELD_CONFIGS = [
  { key: 'programming_languages', profileKey: 'programming_languages', label: 'Programming Languages' },
  { key: 'technical_skills', profileKey: 'technical_skills', label: 'Technical Skills' },
  { key: 'career_interests', profileKey: 'career_interests', label: 'Career Interests' },
]

const SKILL_CATEGORY_LABELS = [
  { key: 'programming_languages', label: 'Programming Languages' },
  { key: 'frameworks', label: 'Frameworks & Libraries' },
  { key: 'databases', label: 'Databases' },
  { key: 'development_tools', label: 'Tools & DevOps' },
  { key: 'cloud_platforms', label: 'Cloud Platforms' },
  { key: 'other_skills', label: 'Other Skills' },
]

function normalizeList(value) {
  if (!Array.isArray(value)) return []
  return value.map((item) => String(item).trim()).filter(Boolean)
}

function getProfileValue(profile, profileKey) {
  if (!profile) return null
  if (profileKey === 'college') {
    return profile.college ?? profile.college_name ?? null
  }
  return profile[profileKey] ?? null
}

function isEmptyValue(value) {
  if (value === null || value === undefined) return true
  if (Array.isArray(value)) return value.length === 0
  return String(value).trim() === ''
}

function valuesEqual(a, b) {
  if (Array.isArray(a) || Array.isArray(b)) {
    const la = normalizeList(a).map((v) => v.toLowerCase())
    const lb = normalizeList(b).map((v) => v.toLowerCase())
    if (la.length !== lb.length) return false
    const setB = new Set(lb)
    return la.every((item) => setB.has(item))
  }
  return String(a ?? '').trim().toLowerCase() === String(b ?? '').trim().toLowerCase()
}

function buildInitialDraft(parsedData, profile) {
  const autofill = parsedData?.profile_autofill || {}
  const values = {}
  const selected = {}

  for (const cfg of SCALAR_FIELD_CONFIGS) {
    const raw = autofill[cfg.key]
    const extracted = raw === null || raw === undefined ? '' : String(raw).trim()
    values[cfg.profileKey] = extracted

    const existing = getProfileValue(profile, cfg.profileKey)
    const hasExtracted = !isEmptyValue(extracted)
    const hasExisting = !isEmptyValue(existing)
    // Only auto-select empty profile fields; existing differing values stay unchecked until user approves.
    selected[cfg.profileKey] = hasExtracted && !hasExisting
  }

  for (const cfg of LIST_FIELD_CONFIGS) {
    const extracted = normalizeList(autofill[cfg.key])
    values[cfg.profileKey] = extracted

    const existing = normalizeList(getProfileValue(profile, cfg.profileKey))
    const hasExtracted = extracted.length > 0
    const hasExisting = existing.length > 0
    selected[cfg.profileKey] = hasExtracted && !hasExisting
  }

  return { values, selected }
}

function formatReadableFieldName(fieldName) {
  return String(fieldName || '')
    .replace(/_/g, ' ')
    .replace(/\b\w/g, (ch) => ch.toUpperCase())
}

export default function ResumeAutofillReview({
  parsedData,
  profile = null,
  onApplyToProfile,
  onClose,
  highlightMissingSections = true,
}) {
  const initialDraft = useMemo(
    () => buildInitialDraft(parsedData, profile),
    [parsedData, profile],
  )

  const [draftValues, setDraftValues] = useState(initialDraft.values)
  const [selectedFields, setSelectedFields] = useState(initialDraft.selected)
  const [chipInputs, setChipInputs] = useState({})
  const [applying, setApplying] = useState(false)
  const [applyError, setApplyError] = useState(null)
  const [pendingConfirm, setPendingConfirm] = useState(null)

  useEffect(() => {
    setDraftValues(initialDraft.values)
    setSelectedFields(initialDraft.selected)
    setChipInputs({})
    setApplyError(null)
    setPendingConfirm(null)
  }, [initialDraft])

  if (!parsedData) return null

  const personal = parsedData.personal_info || {}
  const education = Array.isArray(parsedData.education) ? parsedData.education : []
  const skills = parsedData.skills || {}
  const workExperience = Array.isArray(parsedData.work_experience) ? parsedData.work_experience : []
  const projects = Array.isArray(parsedData.projects) ? parsedData.projects : []
  const certifications = Array.isArray(parsedData.certifications) ? parsedData.certifications : []
  const unidentifiedFields = Array.isArray(parsedData.unidentified_fields)
    ? parsedData.unidentified_fields
    : []
  const parsingNotes = Array.isArray(parsedData.parsing_notes) ? parsedData.parsing_notes : []

  const selectedCount = Object.entries(selectedFields).filter(([fieldKey, isChecked]) => {
    if (!isChecked) return false
    return !isEmptyValue(draftValues[fieldKey])
  }).length

  function toggleField(fieldKey) {
    setSelectedFields((prev) => ({ ...prev, [fieldKey]: !prev[fieldKey] }))
  }

  function updateScalarValue(fieldKey, nextValue) {
    setDraftValues((prev) => ({ ...prev, [fieldKey]: nextValue }))
  }

  function removeChip(fieldKey, itemToRemove) {
    setDraftValues((prev) => ({
      ...prev,
      [fieldKey]: (prev[fieldKey] || []).filter((item) => item !== itemToRemove),
    }))
  }

  function addChip(fieldKey) {
    const raw = (chipInputs[fieldKey] || '').trim()
    if (!raw) return
    const items = raw
      .split(',')
      .map((s) => s.trim())
      .filter(Boolean)
    if (items.length === 0) return

    setDraftValues((prev) => {
      const existing = prev[fieldKey] || []
      const seen = new Set(existing.map((i) => i.toLowerCase()))
      const merged = [...existing]
      for (const item of items) {
        if (!seen.has(item.toLowerCase())) {
          seen.add(item.toLowerCase())
          merged.push(item)
        }
      }
      return { ...prev, [fieldKey]: merged }
    })
    setSelectedFields((prev) => ({ ...prev, [fieldKey]: true }))
    setChipInputs((prev) => ({ ...prev, [fieldKey]: '' }))
  }

  function handleRequestApply() {
    if (!onApplyToProfile) return
    const payload = {}
    const previewRows = []

    const formatPreview = (val) => {
      if (isEmptyValue(val)) return 'Not set'
      return Array.isArray(val) ? val.join(', ') : String(val)
    }

    for (const cfg of SCALAR_FIELD_CONFIGS) {
      if (!selectedFields[cfg.profileKey]) continue
      const raw = String(draftValues[cfg.profileKey] ?? '').trim()
      if (!raw) continue
      let nextVal = raw
      if (cfg.type === 'number') {
        const parsedNum = Number(raw)
        if (!Number.isInteger(parsedNum) || parsedNum < 1950 || parsedNum > 2100) {
          setApplyError(`${cfg.label} must be a valid four-digit year.`)
          return
        }
        nextVal = parsedNum
      }
      payload[cfg.profileKey] = nextVal
      const existingVal = getProfileValue(profile, cfg.profileKey)
      previewRows.push({
        fieldKey: cfg.profileKey,
        label: cfg.label,
        existingDisplay: formatPreview(existingVal),
        nextDisplay: formatPreview(nextVal),
        willOverwrite: !isEmptyValue(existingVal) && !valuesEqual(existingVal, nextVal),
      })
    }

    for (const cfg of LIST_FIELD_CONFIGS) {
      if (!selectedFields[cfg.profileKey]) continue
      const items = normalizeList(draftValues[cfg.profileKey])
      if (items.length > 0) {
        payload[cfg.profileKey] = items
        const existingItems = normalizeList(getProfileValue(profile, cfg.profileKey))
        previewRows.push({
          fieldKey: cfg.profileKey,
          label: cfg.label,
          existingDisplay: formatPreview(existingItems),
          nextDisplay: formatPreview(items),
          willOverwrite: existingItems.length > 0 && !valuesEqual(existingItems, items),
        })
      }
    }

    if (Object.keys(payload).length === 0) {
      setApplyError('Select at least one non-empty extracted field to apply to your profile.')
      return
    }

    setApplyError(null)
    setPendingConfirm({ payload, previewRows })
  }

  async function handleConfirmApply() {
    if (!pendingConfirm || !onApplyToProfile) return
    setApplyError(null)
    setApplying(true)
    try {
      await onApplyToProfile(pendingConfirm.payload)
      setPendingConfirm(null)
    } catch (error) {
      setApplyError(error?.message || 'Failed to apply extracted details to your profile.')
    } finally {
      setApplying(false)
    }
  }

  return (
    <div
      role="region"
      aria-label="Resume autofill review"
      className="mt-4 space-y-5 rounded-xl border border-brand-200 bg-slate-50/80 p-5"
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <div className="flex items-center gap-2">
            <Sparkles className="h-4 w-4 text-brand-600" aria-hidden="true" />
            <h3 className="text-sm font-semibold text-gray-900">
              Review Extracted Resume Details
            </h3>
            <Badge variant="brand">Review before saving</Badge>
          </div>
          <p className="mt-1 text-xs text-slate-600">
            Verify or edit extracted details before applying them to your profile. Existing profile
            fields with different values stay protected unless you explicitly check them.
          </p>
        </div>
        {onClose && (
          <button
            type="button"
            onClick={onClose}
            aria-label="Close review panel"
            className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-200/70 hover:text-slate-800"
          >
            <X className="h-4 w-4" aria-hidden="true" />
          </button>
        )}
      </div>

      {parsedData.requires_ocr && (
        <Alert variant="warning">
          This PDF contains little or no selectable text (likely a scanned image PDF). Upload a
          text-based PDF or DOCX file, or enter your details manually on your profile.
        </Alert>
      )}

      {parsingNotes.length > 0 && !parsedData.requires_ocr && (
        <Alert variant="info">{parsingNotes.join(' ')}</Alert>
      )}

      <div className="flex items-start gap-2 rounded-lg border border-emerald-200 bg-emerald-50/70 px-3 py-2 text-xs text-emerald-900">
        <ShieldCheck className="mt-0.5 h-4 w-4 shrink-0 text-emerald-700" aria-hidden="true" />
        <span>
          Privacy protection active: Aadhaar, PAN, bank account, card numbers, and secrets are
          automatically excluded and never copied to your profile.
        </span>
      </div>

      {applyError && <Alert variant="error">{applyError}</Alert>}

      {/* 1. Profile Autofill Selection Grid (Scalar Fields) */}
      <div className="space-y-3 rounded-lg border border-slate-200 bg-white p-4">
        <div className="flex items-center justify-between gap-2">
          <h4 className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wide text-slate-700">
            <User className="h-3.5 w-3.5 text-brand-600" aria-hidden="true" />
            Profile Fields Ready to Autofill
          </h4>
          <span className="text-xs text-slate-500">{selectedCount} selected</span>
        </div>

        <div className="grid gap-3 sm:grid-cols-2">
          {SCALAR_FIELD_CONFIGS.map((cfg) => {
            const draftVal = draftValues[cfg.profileKey] ?? ''
            const hasInitialExtracted = !isEmptyValue(initialDraft.values[cfg.profileKey])
            const existingVal = getProfileValue(profile, cfg.profileKey)
            const hasExisting = !isEmptyValue(existingVal)
            const hasExtracted = !isEmptyValue(draftVal)
            const hasConflict = hasExisting && hasExtracted && !valuesEqual(existingVal, draftVal)
            const alreadyMatches = hasExisting && hasExtracted && valuesEqual(existingVal, draftVal)
            const isChecked = Boolean(selectedFields[cfg.profileKey])

            if (!hasInitialExtracted && !hasExisting) return null

            return (
              <div
                key={cfg.profileKey}
                className={`rounded-lg border p-3 ${
                  cfg.type === 'textarea' ? 'sm:col-span-2' : ''
                } ${isChecked ? 'border-brand-300 bg-brand-50/30' : 'border-slate-200 bg-slate-50/40'}`}
              >
                <div className="flex items-center justify-between gap-2">
                  <label className="flex cursor-pointer items-center gap-2 text-xs font-semibold text-gray-900">
                    <input
                      type="checkbox"
                      checked={isChecked}
                      disabled={!hasExtracted || applying}
                      onChange={() => toggleField(cfg.profileKey)}
                      aria-label={`Apply ${cfg.label}`}
                      className="h-4 w-4 rounded border-gray-300 text-brand-600 focus:ring-brand-500"
                    />
                    {cfg.label}
                  </label>
                  {hasConflict ? (
                    <Badge variant="warning">Keep existing</Badge>
                  ) : alreadyMatches ? (
                    <Badge variant="neutral">Matches profile</Badge>
                  ) : hasExtracted ? (
                    <Badge variant="success">Empty in profile</Badge>
                  ) : (
                    <Badge variant="neutral">Not found</Badge>
                  )}
                </div>

                {hasExisting && (
                  <p className="mt-1.5 text-xs text-slate-500">
                    Current profile:{' '}
                    <span className="font-medium text-slate-700">{String(existingVal)}</span>
                  </p>
                )}

                {cfg.type === 'textarea' ? (
                  <textarea
                    rows={3}
                    value={draftVal}
                    disabled={applying}
                    aria-label={`Extracted ${cfg.label}`}
                    onChange={(e) => updateScalarValue(cfg.profileKey, e.target.value)}
                    placeholder={`No ${cfg.label.toLowerCase()} detected`}
                    className="mt-2 block w-full rounded-md border border-slate-300 bg-white px-2.5 py-1.5 text-xs text-gray-900 focus:border-brand-500 focus:outline-none focus:ring-1 focus:ring-brand-500"
                  />
                ) : (
                  <input
                    type={cfg.type === 'number' ? 'number' : 'text'}
                    value={draftVal}
                    disabled={applying}
                    aria-label={`Extracted ${cfg.label}`}
                    onChange={(e) => updateScalarValue(cfg.profileKey, e.target.value)}
                    placeholder={`No ${cfg.label.toLowerCase()} detected`}
                    className="mt-2 block w-full rounded-md border border-slate-300 bg-white px-2.5 py-1.5 text-xs text-gray-900 focus:border-brand-500 focus:outline-none focus:ring-1 focus:ring-brand-500"
                  />
                )}
              </div>
            )
          })}
        </div>

        {/* Tag/List Autofill Fields */}
        <div className="grid gap-3 pt-1">
          {LIST_FIELD_CONFIGS.map((cfg) => {
            const items = draftValues[cfg.profileKey] || []
            const hasInitialExtracted = normalizeList(initialDraft.values[cfg.profileKey]).length > 0
            const existingItems = normalizeList(getProfileValue(profile, cfg.profileKey))
            const hasExisting = existingItems.length > 0
            const hasExtracted = items.length > 0
            const hasConflict = hasExisting && hasExtracted && !valuesEqual(existingItems, items)
            const isChecked = Boolean(selectedFields[cfg.profileKey])

            if (!hasInitialExtracted && !hasExisting) return null

            return (
              <div
                key={cfg.profileKey}
                className={`rounded-lg border p-3 ${
                  isChecked ? 'border-brand-300 bg-brand-50/30' : 'border-slate-200 bg-slate-50/40'
                }`}
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <label className="flex cursor-pointer items-center gap-2 text-xs font-semibold text-gray-900">
                    <input
                      type="checkbox"
                      checked={isChecked}
                      disabled={!hasExtracted || applying}
                      onChange={() => toggleField(cfg.profileKey)}
                      aria-label={`Apply ${cfg.label}`}
                      className="h-4 w-4 rounded border-gray-300 text-brand-600 focus:ring-brand-500"
                    />
                    {cfg.label}
                  </label>
                  {hasConflict ? (
                    <Badge variant="warning">Keep existing</Badge>
                  ) : hasExtracted ? (
                    <Badge variant="success">Empty in profile</Badge>
                  ) : (
                    <Badge variant="neutral">Not found</Badge>
                  )}
                </div>

                {hasExisting && (
                  <p className="mt-1.5 text-xs text-slate-500">
                    Current profile:{' '}
                    <span className="font-medium text-slate-700">{existingItems.join(', ')}</span>
                  </p>
                )}

                <div className="mt-2 flex flex-wrap gap-1.5">
                  {items.map((item) => (
                    <span
                      key={item}
                      className="inline-flex items-center gap-1 rounded-full bg-white px-2.5 py-0.5 text-xs font-medium text-slate-800 ring-1 ring-slate-200"
                    >
                      {item}
                      <button
                        type="button"
                        disabled={applying}
                        onClick={() => removeChip(cfg.profileKey, item)}
                        aria-label={`Remove ${item} from ${cfg.label}`}
                        className="rounded-full p-0.5 text-slate-400 hover:bg-slate-100 hover:text-slate-700"
                      >
                        <X className="h-3 w-3" aria-hidden="true" />
                      </button>
                    </span>
                  ))}
                  {items.length === 0 && (
                    <span className="text-xs italic text-slate-400">No items selected</span>
                  )}
                </div>

                <div className="mt-2 flex gap-2">
                  <input
                    type="text"
                    value={chipInputs[cfg.profileKey] || ''}
                    disabled={applying}
                    aria-label={`Add item to ${cfg.label}`}
                    onChange={(e) =>
                      setChipInputs((prev) => ({ ...prev, [cfg.profileKey]: e.target.value }))
                    }
                    onKeyDown={(e) => {
                      if (e.key === 'Enter') {
                        e.preventDefault()
                        addChip(cfg.profileKey)
                      }
                    }}
                    placeholder={`Add ${cfg.label.toLowerCase()}…`}
                    className="block flex-1 rounded-md border border-slate-300 bg-white px-2.5 py-1 text-xs text-gray-900 focus:border-brand-500 focus:outline-none focus:ring-1 focus:ring-brand-500"
                  />
                  <button
                    type="button"
                    disabled={applying}
                    onClick={() => addChip(cfg.profileKey)}
                    className="rounded-md border border-slate-300 bg-white px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50"
                  >
                    Add
                  </button>
                </div>
              </div>
            )
          })}
        </div>
      </div>

      {/* 2. Categorized Skills & Additional Parsed Sections Summary */}
      <div className="grid gap-4 lg:grid-cols-2">
        {/* Detected Contact & Account Info */}
        <div className="rounded-lg border border-slate-200 bg-white p-4">
          <h4 className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wide text-slate-700">
            <User className="h-3.5 w-3.5 text-brand-600" aria-hidden="true" />
            Detected Personal & Contact Details
          </h4>
          <dl className="mt-2.5 space-y-1.5 text-xs">
            <div className="flex justify-between gap-2">
              <dt className="text-slate-500">Email</dt>
              <dd className="font-medium text-slate-800">{personal.email || 'Not detected'}</dd>
            </div>
            <div className="flex justify-between gap-2">
              <dt className="text-slate-500">Location</dt>
              <dd className="font-medium text-slate-800">{personal.location || 'Not detected'}</dd>
            </div>
          </dl>
        </div>

        {/* Categorized Skills Breakdown */}
        <div className="rounded-lg border border-slate-200 bg-white p-4">
          <h4 className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wide text-slate-700">
            <Wrench className="h-3.5 w-3.5 text-brand-600" aria-hidden="true" />
            Categorized Technical Skills
          </h4>
          <div className="mt-2.5 space-y-2">
            {SKILL_CATEGORY_LABELS.filter(
              (cat) => Array.isArray(skills[cat.key]) && skills[cat.key].length > 0,
            ).map((cat) => (
              <div key={cat.key} className="text-xs">
                <span className="font-medium text-slate-600">{cat.label}: </span>
                <span className="text-slate-800">{skills[cat.key].join(', ')}</span>
              </div>
            ))}
            {SKILL_CATEGORY_LABELS.every(
              (cat) => !Array.isArray(skills[cat.key]) || skills[cat.key].length === 0,
            ) && <p className="text-xs text-slate-500">No technical skills detected.</p>}
          </div>
        </div>

        {/* Education Entries */}
        {education.length > 0 && (
          <div className="rounded-lg border border-slate-200 bg-white p-4">
            <h4 className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wide text-slate-700">
              <GraduationCap className="h-3.5 w-3.5 text-brand-600" aria-hidden="true" />
              Education ({education.length})
            </h4>
            <ul className="mt-2.5 space-y-2 text-xs">
              {education.map((edu, idx) => (
                <li key={idx} className="rounded-md bg-slate-50 p-2">
                  <p className="font-semibold text-gray-900">
                    {[edu.degree, edu.specialization].filter(Boolean).join(' — ') ||
                      'Education Entry'}
                  </p>
                  {edu.institution_name && (
                    <p className="text-slate-600">{edu.institution_name}</p>
                  )}
                  <p className="text-slate-500">
                    {[
                      edu.graduation_year ? `Class of ${edu.graduation_year}` : null,
                      edu.cgpa_or_percentage ? `Score: ${edu.cgpa_or_percentage}` : null,
                    ]
                      .filter(Boolean)
                      .join(' · ')}
                  </p>
                </li>
              ))}
            </ul>
          </div>
        )}

        {/* Work Experience Entries */}
        {workExperience.length > 0 && (
          <div className="rounded-lg border border-slate-200 bg-white p-4">
            <h4 className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wide text-slate-700">
              <Briefcase className="h-3.5 w-3.5 text-brand-600" aria-hidden="true" />
              Work Experience ({workExperience.length})
            </h4>
            <ul className="mt-2.5 space-y-2 text-xs">
              {workExperience.map((exp, idx) => (
                <li key={idx} className="rounded-md bg-slate-50 p-2">
                  <p className="font-semibold text-gray-900">
                    {[exp.job_title, exp.company_name].filter(Boolean).join(' @ ') ||
                      'Experience Entry'}
                  </p>
                  {exp.duration && <p className="text-slate-500">{exp.duration}</p>}
                  {Array.isArray(exp.responsibilities) && exp.responsibilities.length > 0 && (
                    <p className="mt-1 text-slate-600">{exp.responsibilities[0]}</p>
                  )}
                </li>
              ))}
            </ul>
          </div>
        )}

        {/* Projects */}
        {projects.length > 0 && (
          <div className="rounded-lg border border-slate-200 bg-white p-4">
            <h4 className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wide text-slate-700">
              <FolderGit2 className="h-3.5 w-3.5 text-brand-600" aria-hidden="true" />
              Projects ({projects.length})
            </h4>
            <ul className="mt-2.5 space-y-2 text-xs">
              {projects.map((proj, idx) => (
                <li key={idx} className="rounded-md bg-slate-50 p-2">
                  <p className="font-semibold text-gray-900">{proj.project_name || 'Project'}</p>
                  {proj.description && <p className="text-slate-600">{proj.description}</p>}
                  {Array.isArray(proj.technologies_used) && proj.technologies_used.length > 0 && (
                    <p className="mt-0.5 text-slate-500">
                      Tech: {proj.technologies_used.join(', ')}
                    </p>
                  )}
                </li>
              ))}
            </ul>
          </div>
        )}

        {/* Certifications */}
        {certifications.length > 0 && (
          <div className="rounded-lg border border-slate-200 bg-white p-4">
            <h4 className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wide text-slate-700">
              <Award className="h-3.5 w-3.5 text-brand-600" aria-hidden="true" />
              Certifications ({certifications.length})
            </h4>
            <ul className="mt-2.5 space-y-1.5 text-xs">
              {certifications.map((cert, idx) => (
                <li key={idx} className="rounded-md bg-slate-50 p-2">
                  <p className="font-semibold text-gray-900">
                    {cert.certification_name || 'Certification'}
                  </p>
                  <p className="text-slate-500">
                    {[cert.issuing_organization, cert.completion_date].filter(Boolean).join(' · ')}
                  </p>
                </li>
              ))}
            </ul>
          </div>
        )}
      </div>

      {/* Unidentified Fields */}
      {highlightMissingSections && unidentifiedFields.length > 0 && (
        <div className="rounded-lg border border-slate-200 bg-white px-4 py-3 text-xs">
          <p className="font-semibold text-slate-700">Fields not detected in this resume:</p>
          <div className="mt-1.5 flex flex-wrap gap-1.5">
            {unidentifiedFields.map((field) => (
              <Badge key={field} variant="neutral">
                {formatReadableFieldName(field)}
              </Badge>
            ))}
          </div>
        </div>
      )}

      {/* Footer Approval Bar */}
      <div className="flex flex-wrap items-center justify-end gap-3 border-t border-slate-200 pt-3">
        {onClose && (
          <button
            type="button"
            disabled={applying}
            onClick={onClose}
            className="rounded-lg border border-gray-300 bg-white px-4 py-2 text-sm font-medium text-gray-700 hover:bg-gray-50 disabled:opacity-60"
          >
            Close
          </button>
        )}
        <div className="sm:w-52">
          <SubmitButton
            type="button"
            onClick={handleRequestApply}
            loading={applying}
            loadingLabel="Applying to profile…"
            disabled={applying || selectedCount === 0}
          >
            <CheckCircle2 className="h-4 w-4" aria-hidden="true" />
            Apply to Profile ({selectedCount})
          </SubmitButton>
        </div>
      </div>

      <ConfirmDialog
        open={Boolean(pendingConfirm)}
        onClose={() => setPendingConfirm(null)}
        onConfirm={handleConfirmApply}
        title="Are you sure you want to update your profile?"
        description="Review the fields that will be updated. Existing values are only replaced if you explicitly selected them."
        confirmLabel="Confirm Update"
        busyLabel="Updating profile…"
        busy={applying}
        error={applyError}
        maxWidth="max-w-lg"
      >
        {pendingConfirm && (
          <div className="max-h-64 space-y-2 overflow-y-auto rounded-xl border border-slate-200 bg-slate-50/70 p-3 text-xs">
            {pendingConfirm.previewRows.map((row) => (
              <div
                key={row.fieldKey}
                className="rounded-lg border border-slate-200 bg-white p-2.5"
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="font-semibold text-slate-900">{row.label}</span>
                  {row.willOverwrite ? (
                    <Badge variant="warning">Replaces existing</Badge>
                  ) : (
                    <Badge variant="success">New value</Badge>
                  )}
                </div>
                <p className="mt-1 text-slate-500">
                  Existing: <span className="text-slate-700">{row.existingDisplay}</span>
                </p>
                <p className="mt-0.5 text-slate-500">
                  New extracted:{' '}
                  <span className="font-medium text-brand-700">{row.nextDisplay}</span>
                </p>
              </div>
            ))}
          </div>
        )}
      </ConfirmDialog>
    </div>
  )
}
