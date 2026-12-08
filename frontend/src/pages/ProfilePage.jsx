import { useEffect, useState } from 'react'
import {
  Briefcase,
  CheckCircle2,
  ExternalLink,
  GraduationCap,
  Pencil,
  User,
  X,
} from 'lucide-react'
import Alert from '../components/Alert'
import FormField from '../components/FormField'
import ResumeSection from '../components/ResumeSection'
import SubmitButton from '../components/SubmitButton'
import {
  Badge,
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
  Skeleton,
} from '../components/ui'
import { useOptionalUserData } from '../context/UserDataContext'
import { useAuth } from '../hooks/useAuth'
import { ApiError } from '../services/api'
import { getProfile, updateProfile } from '../services/profile'
import { getApiErrorMessage } from '../utils/apiErrors'
import {
  ACADEMIC_YEAR_MAX_LENGTH,
  CAREER_OBJECTIVE_MAX_LENGTH,
  COLLEGE_MAX_LENGTH,
  DEGREE_MAX_LENGTH,
  DEPARTMENT_MAX_LENGTH,
  FULL_NAME_MAX_LENGTH,
  GRADUATION_YEAR_MAX,
  GRADUATION_YEAR_MIN,
  PHONE_MAX_LENGTH,
  SEMESTER_MAX_LENGTH,
  SPECIALIZATION_MAX_LENGTH,
  USN_MAX_LENGTH,
  computeProfileCompletion,
  hasErrors,
  parseTagList,
  validateCollege,
  validateDateOfBirth,
  validateFullName,
  validateGraduationYear,
  validateMaxLength,
  validateOptionalUrl,
  validatePhoneNumber,
} from '../utils/validation'

const toNullable = (value) => value.trim() || null

const EMPTY_FORM = {
  full_name: '',
  phone_number: '',
  date_of_birth: '',
  college: '',
  degree: '',
  department: '',
  academic_year: '',
  semester: '',
  usn: '',
  graduation_year: '',
  career_objective: '',
  career_interests: '',
  technical_skills: '',
  programming_languages: '',
  specialization: '',
  linkedin_url: '',
  github_url: '',
  portfolio_url: '',
}

function profileToForm(data) {
  const collegeVal = data.college ?? data.college_name ?? ''
  return {
    full_name: data.full_name ?? '',
    phone_number: data.phone_number ?? '',
    date_of_birth: data.date_of_birth ? String(data.date_of_birth).slice(0, 10) : '',
    college: collegeVal,
    degree: data.degree ?? '',
    department: data.department ?? '',
    academic_year: data.academic_year ?? '',
    semester: data.semester ?? '',
    usn: data.usn ?? '',
    graduation_year: data.graduation_year ? String(data.graduation_year) : '',
    career_objective: data.career_objective ?? '',
    career_interests: Array.isArray(data.career_interests) ? data.career_interests.join(', ') : '',
    technical_skills: Array.isArray(data.technical_skills) ? data.technical_skills.join(', ') : '',
    programming_languages: Array.isArray(data.programming_languages)
      ? data.programming_languages.join(', ')
      : '',
    specialization: data.specialization ?? '',
    linkedin_url: data.linkedin_url ?? '',
    github_url: data.github_url ?? '',
    portfolio_url: data.portfolio_url ?? '',
  }
}

function getInitials(fullName, email) {
  const source = (fullName || '').trim()
  if (source) {
    const parts = source.split(/\s+/).filter(Boolean)
    return parts
      .slice(0, 2)
      .map((part) => part[0].toUpperCase())
      .join('')
  }
  return (email?.[0] ?? 'U').toUpperCase()
}

function listsEqual(a, b) {
  if (a.length !== b.length) return false
  return a.every((val, idx) => val === b[idx])
}

function ReadOnlyField({ label, value, isLink = false }) {
  return (
    <div>
      <dt className="text-xs font-medium uppercase tracking-wide text-slate-400">{label}</dt>
      <dd className="mt-1 text-sm font-medium text-slate-900">
        {value ? (
          isLink ? (
            <a
              href={value}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center gap-1 break-all text-brand-600 hover:underline"
            >
              <span>{value}</span>
              <ExternalLink className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
            </a>
          ) : (
            value
          )
        ) : (
          <span className="font-normal text-slate-400">Not provided</span>
        )}
      </dd>
    </div>
  )
}

function TagGroup({ label, items }) {
  return (
    <div>
      <dt className="text-xs font-medium uppercase tracking-wide text-slate-400">{label}</dt>
      <dd className="mt-1.5">
        {items && items.length > 0 ? (
          <div className="flex flex-wrap gap-1.5">
            {items.map((item) => (
              <Badge key={item} variant="brand">
                {item}
              </Badge>
            ))}
          </div>
        ) : (
          <span className="text-sm text-slate-400">Not provided</span>
        )}
      </dd>
    </div>
  )
}

export default function ProfilePage() {
  const { user } = useAuth()
  const userData = useOptionalUserData()

  const [profile, setProfile] = useState(userData?.profile ?? null)
  const [loading, setLoading] = useState(!userData?.profile)
  const [loadError, setLoadError] = useState(null)
  const [reloadKey, setReloadKey] = useState(0)

  const [editing, setEditing] = useState(false)
  const [form, setForm] = useState(EMPTY_FORM)
  const [errors, setErrors] = useState({})
  const [formError, setFormError] = useState(null)
  const [saved, setSaved] = useState(false)
  const [saving, setSaving] = useState(false)

  function applyProfile(data) {
    setProfile(data)
    setForm(profileToForm(data))
  }

  async function persistProfileChanges(changes) {
    const updated = userData?.saveProfile
      ? await userData.saveProfile(changes)
      : await updateProfile(changes)
    if (!updated || typeof updated !== 'object') {
      throw new Error('Invalid profile response.')
    }
    applyProfile(updated)
    userData?.setProfile?.(updated)
    return updated
  }

  async function handleResumeAutofillApplied(changes) {
    await persistProfileChanges(changes)
    setSaved(true)
  }

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setLoadError(null)

    getProfile()
      .then((data) => {
        if (cancelled) return
        if (!data || typeof data !== 'object') {
          setLoadError('Received an invalid response from the server.')
          return
        }
        applyProfile(data)
        userData?.setProfile?.(data)
      })
      .catch((error) => {
        if (!cancelled) setLoadError(getApiErrorMessage(error))
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })

    return () => {
      cancelled = true
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [reloadKey])

  function getChanges() {
    if (!profile) return {}
    const savedForm = profileToForm(profile)
    const changes = {}

    const scalarFields = [
      'full_name',
      'phone_number',
      'date_of_birth',
      'college',
      'degree',
      'department',
      'academic_year',
      'semester',
      'usn',
      'career_objective',
      'specialization',
      'linkedin_url',
      'github_url',
      'portfolio_url',
    ]

    for (const field of scalarFields) {
      const nextVal = toNullable(form[field])
      const prevVal = toNullable(savedForm[field])
      if (nextVal !== prevVal) changes[field] = nextVal
    }

    const nextGrad = form.graduation_year.trim() ? Number(form.graduation_year.trim()) : null
    const prevGrad = savedForm.graduation_year.trim() ? Number(savedForm.graduation_year.trim()) : null
    if (nextGrad !== prevGrad) changes.graduation_year = nextGrad

    for (const listField of ['career_interests', 'technical_skills', 'programming_languages']) {
      const nextList = parseTagList(form[listField])
      const prevList = Array.isArray(profile[listField]) ? profile[listField] : []
      if (!listsEqual(nextList, prevList)) changes[listField] = nextList
    }

    return changes
  }

  const hasChanges = profile ? Object.keys(getChanges()).length > 0 : false

  function handleFieldChange(field) {
    return (event) => {
      const value = event.target.value
      setForm((prev) => ({ ...prev, [field]: value }))
      setSaved(false)
      setFormError(null)
      setErrors((current) => ({ ...current, [field]: null }))
    }
  }

  function handleCancelEdit() {
    if (profile) setForm(profileToForm(profile))
    setErrors({})
    setFormError(null)
    setEditing(false)
  }

  async function handleSubmit(event) {
    event.preventDefault()
    const nextErrors = {
      full_name: validateFullName(form.full_name),
      phone_number: validatePhoneNumber(form.phone_number),
      date_of_birth: validateDateOfBirth(form.date_of_birth),
      college: validateCollege(form.college),
      degree: validateMaxLength('Degree', DEGREE_MAX_LENGTH)(form.degree),
      department: validateMaxLength('Department / Branch', DEPARTMENT_MAX_LENGTH)(form.department),
      academic_year: validateMaxLength('Academic year', ACADEMIC_YEAR_MAX_LENGTH)(
        form.academic_year,
      ),
      semester: validateMaxLength('Semester', SEMESTER_MAX_LENGTH)(form.semester),
      usn: validateMaxLength('USN / Registration Number', USN_MAX_LENGTH)(form.usn),
      graduation_year: validateGraduationYear(form.graduation_year),
      career_objective: validateMaxLength('Career objective', CAREER_OBJECTIVE_MAX_LENGTH)(
        form.career_objective,
      ),
      specialization: validateMaxLength('Areas of specialization', SPECIALIZATION_MAX_LENGTH)(
        form.specialization,
      ),
      linkedin_url: validateOptionalUrl('LinkedIn URL', form.linkedin_url),
      github_url: validateOptionalUrl('GitHub URL', form.github_url),
      portfolio_url: validateOptionalUrl('Portfolio Website URL', form.portfolio_url),
    }

    setErrors(nextErrors)
    if (hasErrors(nextErrors)) return

    const changes = getChanges()
    if (Object.keys(changes).length === 0) {
      setEditing(false)
      return
    }

    setFormError(null)
    setSaved(false)
    setSaving(true)
    try {
      await persistProfileChanges(changes)
      setSaved(true)
      setEditing(false)
    } catch (error) {
      if (error instanceof ApiError && error.status === 422 && Array.isArray(error.details)) {
        const fieldErrors = {}
        const otherMessages = []
        error.details.forEach(({ field, message }) => {
          const mappedField = field === 'college_name' ? 'college' : field
          if (mappedField in EMPTY_FORM) fieldErrors[mappedField] = message
          else otherMessages.push(message)
        })
        setErrors(fieldErrors)
        if (otherMessages.length > 0 || Object.keys(fieldErrors).length === 0) {
          setFormError(otherMessages.join(' ') || getApiErrorMessage(error))
        }
      } else {
        setFormError(getApiErrorMessage(error))
      }
    } finally {
      setSaving(false)
    }
  }

  if (loading) {
    return (
      <div role="status" aria-busy="true" className="mx-auto max-w-4xl space-y-6">
        <span className="sr-only">Loading your profile…</span>
        <div>
          <Skeleton className="h-7 w-48" />
          <Skeleton className="mt-2 h-4 w-72" />
        </div>
        {[0, 1, 2].map((idx) => (
          <Card key={idx}>
            <CardContent className="space-y-4">
              <Skeleton className="h-5 w-36" />
              <div className="grid gap-4 sm:grid-cols-2">
                <Skeleton className="h-11 w-full" />
                <Skeleton className="h-11 w-full" />
              </div>
            </CardContent>
          </Card>
        ))}
      </div>
    )
  }

  const displayEmail = profile?.email || user?.email || ''
  const memberSince = profile?.created_at
    ? new Date(profile.created_at).toLocaleDateString(undefined, {
        year: 'numeric',
        month: 'long',
        day: 'numeric',
      })
    : null
  const completion = computeProfileCompletion(profile)
  const initials = getInitials(profile?.full_name, displayEmail)

  return (
    <div className="mx-auto max-w-4xl space-y-6">
      <div className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-slate-900">Your profile</h1>
          <p className="mt-1 text-sm text-slate-500">
            Manage your personal, educational, and professional career details.
          </p>
        </div>

        {!loadError && !editing && (
          <button
            type="button"
            onClick={() => {
              setSaved(false)
              setFormError(null)
              setEditing(true)
            }}
            className="inline-flex items-center gap-2 self-start rounded-xl bg-brand-600 px-4 py-2.5 text-sm font-semibold text-white shadow-xs transition hover:bg-brand-700 focus:outline-none focus-visible:ring-2 focus-visible:ring-brand-500 focus-visible:ring-offset-2 sm:self-auto"
          >
            <Pencil className="h-4 w-4" aria-hidden="true" />
            Edit Profile
          </button>
        )}

        {!loadError && editing && (
          <button
            type="button"
            onClick={handleCancelEdit}
            disabled={saving}
            className="inline-flex items-center gap-2 self-start rounded-xl border border-slate-300 bg-white px-4 py-2.5 text-sm font-medium text-slate-700 transition hover:bg-slate-50 focus:outline-none focus-visible:ring-2 focus-visible:ring-brand-500 disabled:opacity-60 sm:self-auto"
          >
            <X className="h-4 w-4" aria-hidden="true" />
            Cancel
          </button>
        )}
      </div>

      {saved && <Alert variant="success">Your profile has been updated.</Alert>}
      {formError && <Alert variant="error">{formError}</Alert>}

      {loadError ? (
        <div className="space-y-3">
          <Alert variant="error">{loadError}</Alert>
          <button
            type="button"
            onClick={() => setReloadKey((key) => key + 1)}
            className="rounded-xl border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-700 transition hover:bg-slate-50 focus:outline-none focus-visible:ring-2 focus-visible:ring-brand-500 focus-visible:ring-offset-2"
          >
            Try again
          </button>
        </div>
      ) : (
        <>
          {/* Profile header & completion status */}
          <Card aria-labelledby="account-heading">
            <CardContent className="flex flex-col gap-5 sm:flex-row sm:items-center sm:justify-between">
              <div className="flex items-center gap-4">
                <div
                  aria-label="Profile initials avatar"
                  className="flex h-14 w-14 shrink-0 items-center justify-center rounded-2xl bg-navy-900 text-lg font-semibold text-white shadow-xs"
                >
                  {initials}
                </div>
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    <h2 id="account-heading" className="truncate text-lg font-semibold text-slate-900">
                      {profile?.full_name?.trim() || 'Student Profile'}
                    </h2>
                    <Badge
                      variant={profile?.role === 'admin' ? 'teal' : 'brand'}
                      dot
                      className="capitalize"
                    >
                      {profile?.role || 'user'}
                    </Badge>
                  </div>
                  <p className="mt-0.5 truncate text-sm text-slate-500">{displayEmail}</p>
                  <p className="mt-1 text-xs text-slate-400">
                    {memberSince ? `Member since ${memberSince} · ` : ''}
                    Email and role are managed by authentication (read-only).
                  </p>
                </div>
              </div>

              {completion && (
                <div className="min-w-[220px] rounded-xl border border-slate-200/80 bg-slate-50/70 p-3.5">
                  <div className="flex items-center justify-between gap-3 text-xs font-semibold text-slate-700">
                    <span className="inline-flex items-center gap-1.5">
                      <CheckCircle2 className="h-3.5 w-3.5 text-teal-600" aria-hidden="true" />
                      Profile completion
                    </span>
                    <span className="font-mono text-slate-900">{completion.percent}%</span>
                  </div>
                  <div className="mt-2 h-2 overflow-hidden rounded-full bg-slate-200">
                    <div
                      className="h-full rounded-full bg-teal-600 transition-all"
                      style={{ width: `${completion.percent}%` }}
                    />
                  </div>
                  <p className="mt-1.5 text-[11px] text-slate-500">
                    {completion.done} of {completion.total} profile fields completed
                  </p>
                </div>
              )}
            </CardContent>
          </Card>

          {editing ? (
            <form onSubmit={handleSubmit} noValidate className="space-y-6">
              {/* A. Personal Information */}
              <Card aria-labelledby="personal-edit-heading">
                <CardHeader>
                  <CardTitle id="personal-edit-heading" className="flex items-center gap-2">
                    <User className="h-4 w-4 text-brand-600" aria-hidden="true" />
                    Personal Information
                  </CardTitle>
                  <CardDescription>
                    Your name, verified account email (read-only), phone, and birth date. Profile
                    avatars display your account initials.
                  </CardDescription>
                </CardHeader>
                <CardContent className="grid gap-4 sm:grid-cols-2">
                  <FormField
                    label="Full name"
                    name="full_name"
                    autoComplete="name"
                    placeholder="e.g., Asha Rao"
                    value={form.full_name}
                    onChange={handleFieldChange('full_name')}
                    error={errors.full_name}
                    hint={`Up to ${FULL_NAME_MAX_LENGTH} characters.`}
                    disabled={saving}
                  />
                  <FormField
                    label="Email address (read-only)"
                    name="email"
                    value={displayEmail}
                    disabled
                    readOnly
                    hint="Managed by Supabase Authentication."
                  />
                  <FormField
                    label="Phone number"
                    name="phone_number"
                    type="tel"
                    autoComplete="tel"
                    placeholder="e.g., +91 98765 43210"
                    value={form.phone_number}
                    onChange={handleFieldChange('phone_number')}
                    error={errors.phone_number}
                    hint={`Optional. Up to ${PHONE_MAX_LENGTH} characters.`}
                    disabled={saving}
                  />
                  <FormField
                    label="Date of birth"
                    name="date_of_birth"
                    type="date"
                    value={form.date_of_birth}
                    onChange={handleFieldChange('date_of_birth')}
                    error={errors.date_of_birth}
                    hint="Optional."
                    disabled={saving}
                  />
                </CardContent>
              </Card>

              {/* B. Educational Information */}
              <Card aria-labelledby="education-edit-heading">
                <CardHeader>
                  <CardTitle id="education-edit-heading" className="flex items-center gap-2">
                    <GraduationCap className="h-4 w-4 text-brand-600" aria-hidden="true" />
                    Educational Information
                  </CardTitle>
                  <CardDescription>
                    Keep your institution and academic progress details accurate.
                  </CardDescription>
                </CardHeader>
                <CardContent className="grid gap-4 sm:grid-cols-2">
                  <div className="sm:col-span-2">
                    <FormField
                      label="College / University Name"
                      name="college"
                      autoComplete="organization"
                      placeholder="e.g., State Engineering College"
                      value={form.college}
                      onChange={handleFieldChange('college')}
                      error={errors.college}
                      hint={`Optional. Up to ${COLLEGE_MAX_LENGTH} characters.`}
                      disabled={saving}
                    />
                  </div>
                  <FormField
                    label="Degree"
                    name="degree"
                    placeholder="e.g., B.E. / B.Tech / MCA"
                    value={form.degree}
                    onChange={handleFieldChange('degree')}
                    error={errors.degree}
                    disabled={saving}
                  />
                  <FormField
                    label="Department / Branch"
                    name="department"
                    placeholder="e.g., Computer Science & Engineering"
                    value={form.department}
                    onChange={handleFieldChange('department')}
                    error={errors.department}
                    disabled={saving}
                  />
                  <FormField
                    label="Current Academic Year"
                    name="academic_year"
                    placeholder="e.g., 3rd Year / Final Year"
                    value={form.academic_year}
                    onChange={handleFieldChange('academic_year')}
                    error={errors.academic_year}
                    disabled={saving}
                  />
                  <FormField
                    label="Current Semester"
                    name="semester"
                    placeholder="e.g., 6th Semester"
                    value={form.semester}
                    onChange={handleFieldChange('semester')}
                    error={errors.semester}
                    disabled={saving}
                  />
                  <FormField
                    label="USN / Registration Number"
                    name="usn"
                    placeholder="e.g., 1RV22CS010"
                    value={form.usn}
                    onChange={handleFieldChange('usn')}
                    error={errors.usn}
                    disabled={saving}
                  />
                  <FormField
                    label="Graduation Year"
                    name="graduation_year"
                    type="number"
                    min={GRADUATION_YEAR_MIN}
                    max={GRADUATION_YEAR_MAX}
                    placeholder="e.g., 2026"
                    value={form.graduation_year}
                    onChange={handleFieldChange('graduation_year')}
                    error={errors.graduation_year}
                    disabled={saving}
                  />
                </CardContent>
              </Card>

              {/* C. Professional Information */}
              <Card aria-labelledby="professional-edit-heading">
                <CardHeader>
                  <CardTitle id="professional-edit-heading" className="flex items-center gap-2">
                    <Briefcase className="h-4 w-4 text-brand-600" aria-hidden="true" />
                    Professional Information
                  </CardTitle>
                  <CardDescription>
                    Add comma-separated skills, interests, languages, and verified profile links.
                  </CardDescription>
                </CardHeader>
                <CardContent className="grid gap-4 sm:grid-cols-2">
                  <div className="sm:col-span-2">
                    <label
                      htmlFor="career-objective"
                      className="block text-sm font-medium text-slate-700"
                    >
                      Career Objective
                    </label>
                    <textarea
                      id="career-objective"
                      name="career_objective"
                      rows={3}
                      value={form.career_objective}
                      onChange={handleFieldChange('career_objective')}
                      disabled={saving}
                      placeholder="Summarize your target role, domain focus, and goals."
                      className={`mt-1.5 block w-full rounded-xl border bg-white px-3.5 py-2.5 text-sm text-slate-900 shadow-xs transition placeholder:text-slate-400 focus:outline-none focus:ring-2 ${
                        errors.career_objective
                          ? 'border-rose-400 focus:border-rose-500 focus:ring-rose-200'
                          : 'border-slate-300 focus:border-brand-600 focus:ring-brand-100'
                      }`}
                    />
                    {errors.career_objective ? (
                      <p className="mt-1.5 text-sm text-rose-600">{errors.career_objective}</p>
                    ) : (
                      <p className="mt-1.5 text-xs text-slate-500">
                        Optional. Up to {CAREER_OBJECTIVE_MAX_LENGTH} characters.
                      </p>
                    )}
                  </div>

                  <FormField
                    label="Areas of Specialization"
                    name="specialization"
                    placeholder="e.g., Full-Stack Web, Applied ML"
                    value={form.specialization}
                    onChange={handleFieldChange('specialization')}
                    error={errors.specialization}
                    disabled={saving}
                  />
                  <FormField
                    label="Career Interests"
                    name="career_interests"
                    placeholder="e.g., Backend Engineering, Cloud Security"
                    value={form.career_interests}
                    onChange={handleFieldChange('career_interests')}
                    error={errors.career_interests}
                    hint="Comma-separated list."
                    disabled={saving}
                  />
                  <FormField
                    label="Technical Skills"
                    name="technical_skills"
                    placeholder="e.g., FastAPI, React, PostgreSQL, Docker"
                    value={form.technical_skills}
                    onChange={handleFieldChange('technical_skills')}
                    error={errors.technical_skills}
                    hint="Comma-separated list."
                    disabled={saving}
                  />
                  <FormField
                    label="Programming Languages"
                    name="programming_languages"
                    placeholder="e.g., Python, JavaScript, SQL, Java"
                    value={form.programming_languages}
                    onChange={handleFieldChange('programming_languages')}
                    error={errors.programming_languages}
                    hint="Comma-separated list."
                    disabled={saving}
                  />
                  <FormField
                    label="LinkedIn Profile URL"
                    name="linkedin_url"
                    type="url"
                    placeholder="https://www.linkedin.com/in/username"
                    value={form.linkedin_url}
                    onChange={handleFieldChange('linkedin_url')}
                    error={errors.linkedin_url}
                    disabled={saving}
                  />
                  <FormField
                    label="GitHub Profile URL"
                    name="github_url"
                    type="url"
                    placeholder="https://github.com/username"
                    value={form.github_url}
                    onChange={handleFieldChange('github_url')}
                    error={errors.github_url}
                    disabled={saving}
                  />
                  <div className="sm:col-span-2">
                    <FormField
                      label="Portfolio Website URL (optional)"
                      name="portfolio_url"
                      type="url"
                      placeholder="https://your-portfolio.dev"
                      value={form.portfolio_url}
                      onChange={handleFieldChange('portfolio_url')}
                      error={errors.portfolio_url}
                      disabled={saving}
                    />
                  </div>
                </CardContent>
              </Card>

              <div className="flex flex-col-reverse gap-3 sm:flex-row sm:justify-end">
                <button
                  type="button"
                  onClick={handleCancelEdit}
                  disabled={saving}
                  className="rounded-xl border border-slate-300 bg-white px-4 py-2.5 text-sm font-medium text-slate-700 transition hover:bg-slate-50 focus:outline-none focus-visible:ring-2 focus-visible:ring-brand-500 disabled:opacity-60"
                >
                  Cancel Changes
                </button>
                <div className="sm:w-44">
                  <SubmitButton
                    loading={saving}
                    loadingLabel="Saving…"
                    disabled={saving || !hasChanges}
                  >
                    Save Changes
                  </SubmitButton>
                </div>
              </div>
            </form>
          ) : (
            <div className="space-y-6">
              {/* View Mode: Personal */}
              <Card aria-labelledby="personal-view-heading">
                <CardHeader>
                  <CardTitle id="personal-view-heading" className="flex items-center gap-2">
                    <User className="h-4 w-4 text-brand-600" aria-hidden="true" />
                    Personal Information
                  </CardTitle>
                </CardHeader>
                <CardContent>
                  <dl className="grid gap-5 sm:grid-cols-2">
                    <ReadOnlyField label="Full Name" value={profile?.full_name} />
                    <ReadOnlyField label="Email Address" value={displayEmail} />
                    <ReadOnlyField label="Phone Number" value={profile?.phone_number} />
                    <ReadOnlyField
                      label="Date of Birth"
                      value={
                        profile?.date_of_birth
                          ? new Date(`${String(profile.date_of_birth).slice(0, 10)}T00:00:00`).toLocaleDateString()
                          : null
                      }
                    />
                  </dl>
                </CardContent>
              </Card>

              {/* View Mode: Educational */}
              <Card aria-labelledby="education-view-heading">
                <CardHeader>
                  <CardTitle id="education-view-heading" className="flex items-center gap-2">
                    <GraduationCap className="h-4 w-4 text-brand-600" aria-hidden="true" />
                    Educational Information
                  </CardTitle>
                </CardHeader>
                <CardContent>
                  <dl className="grid gap-5 sm:grid-cols-2">
                    <div className="sm:col-span-2">
                      <ReadOnlyField
                        label="College / University Name"
                        value={profile?.college ?? profile?.college_name}
                      />
                    </div>
                    <ReadOnlyField label="Degree" value={profile?.degree} />
                    <ReadOnlyField label="Department / Branch" value={profile?.department} />
                    <ReadOnlyField label="Current Academic Year" value={profile?.academic_year} />
                    <ReadOnlyField label="Current Semester" value={profile?.semester} />
                    <ReadOnlyField label="USN / Registration Number" value={profile?.usn} />
                    <ReadOnlyField
                      label="Graduation Year"
                      value={profile?.graduation_year ? String(profile.graduation_year) : null}
                    />
                  </dl>
                </CardContent>
              </Card>

              {/* View Mode: Professional */}
              <Card aria-labelledby="professional-view-heading">
                <CardHeader>
                  <CardTitle id="professional-view-heading" className="flex items-center gap-2">
                    <Briefcase className="h-4 w-4 text-brand-600" aria-hidden="true" />
                    Professional Information
                  </CardTitle>
                </CardHeader>
                <CardContent>
                  <dl className="grid gap-5 sm:grid-cols-2">
                    <div className="sm:col-span-2">
                      <ReadOnlyField label="Career Objective" value={profile?.career_objective} />
                    </div>
                    <ReadOnlyField
                      label="Areas of Specialization"
                      value={profile?.specialization}
                    />
                    <TagGroup label="Career Interests" items={profile?.career_interests} />
                    <TagGroup label="Technical Skills" items={profile?.technical_skills} />
                    <TagGroup label="Programming Languages" items={profile?.programming_languages} />
                    <ReadOnlyField
                      label="LinkedIn Profile"
                      value={profile?.linkedin_url}
                      isLink
                    />
                    <ReadOnlyField label="GitHub Profile" value={profile?.github_url} isLink />
                    <div className="sm:col-span-2">
                      <ReadOnlyField
                        label="Portfolio Website"
                        value={profile?.portfolio_url}
                        isLink
                      />
                    </div>
                  </dl>
                </CardContent>
              </Card>
            </div>
          )}

          <ResumeSection profile={profile} onProfileApplied={handleResumeAutofillApplied} />
        </>
      )}
    </div>
  )
}
