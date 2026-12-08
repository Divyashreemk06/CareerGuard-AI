// Client-side form validation. Each validator returns an error message, or null when valid.
// Mirrors backend Pydantic validation in schemas/profile.py and auth policies.

export const PASSWORD_MIN_LENGTH = 8
export const PASSWORD_MAX_LENGTH = 72 // bcrypt limit used by Supabase

const EMAIL_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/
const PHONE_PATTERN = /^\+?[0-9\s\-()]{7,20}$/

export function validateEmail(value) {
  const email = value.trim()
  if (!email) return 'Email is required.'
  if (email.length > 254) return 'Email is too long.'
  if (!EMAIL_PATTERN.test(email)) return 'Enter a valid email address.'
  return null
}

// Used when creating or changing a password.
export function validateNewPassword(value) {
  if (!value) return 'Password is required.'
  if (value.length < PASSWORD_MIN_LENGTH) {
    return `Password must be at least ${PASSWORD_MIN_LENGTH} characters.`
  }
  if (value.length > PASSWORD_MAX_LENGTH) {
    return `Password must be at most ${PASSWORD_MAX_LENGTH} characters.`
  }
  if (!/[A-Za-z]/.test(value) || !/\d/.test(value)) {
    return 'Password must contain at least one letter and one number.'
  }
  return null
}

// Used on the login form: only check that something was entered, so accounts
// created under a different policy can still sign in.
export function validateLoginPassword(value) {
  return value ? null : 'Password is required.'
}

export function validateConfirmPassword(password, confirmation) {
  if (!confirmation) return 'Please confirm your password.'
  if (password !== confirmation) return 'Passwords do not match.'
  return null
}

// True when a { field: message | null } object contains at least one message.
export function hasErrors(errors) {
  return Object.values(errors).some(Boolean)
}

// Extended profile constants & validators (matches backend schemas/profile.py)
export const FULL_NAME_MAX_LENGTH = 100
export const COLLEGE_MAX_LENGTH = 200
export const PHONE_MAX_LENGTH = 20
export const DEGREE_MAX_LENGTH = 120
export const DEPARTMENT_MAX_LENGTH = 120
export const ACADEMIC_YEAR_MAX_LENGTH = 40
export const SEMESTER_MAX_LENGTH = 40
export const USN_MAX_LENGTH = 60
export const CAREER_OBJECTIVE_MAX_LENGTH = 1000
export const SPECIALIZATION_MAX_LENGTH = 150
export const URL_MAX_LENGTH = 2048
export const GRADUATION_YEAR_MIN = 1980
export const GRADUATION_YEAR_MAX = 2035

export function validateFullName(value, { required = false } = {}) {
  const cleaned = value.trim()
  if (required && !cleaned) return 'Full name is required.'
  if (cleaned.length > FULL_NAME_MAX_LENGTH) {
    return `Name must be at most ${FULL_NAME_MAX_LENGTH} characters.`
  }
  return null
}

export function validateCollege(value, { required = false } = {}) {
  const cleaned = value.trim()
  if (required && !cleaned) return 'College / University is required.'
  if (cleaned.length > COLLEGE_MAX_LENGTH) {
    return `College / University name must be at most ${COLLEGE_MAX_LENGTH} characters.`
  }
  return null
}

export function validatePhoneNumber(value, { required = false } = {}) {
  const cleaned = value.trim()
  if (!cleaned) return required ? 'Phone number is required.' : null
  if (cleaned.length > PHONE_MAX_LENGTH || !PHONE_PATTERN.test(cleaned)) {
    return 'Enter a valid phone number (7 to 20 digits/separators).'
  }
  const digits = cleaned.replace(/\D/g, '').length
  if (digits < 7 || digits > 15) {
    return 'Phone number must contain between 7 and 15 digits.'
  }
  return null
}

export function validateDateOfBirth(value) {
  const cleaned = value.trim()
  if (!cleaned) return null
  if (!/^\d{4}-\d{2}-\d{2}$/.test(cleaned)) {
    return 'Enter a valid date (YYYY-MM-DD).'
  }
  const parsed = new Date(`${cleaned}T00:00:00Z`)
  if (Number.isNaN(parsed.getTime())) return 'Enter a valid date.'
  const min = new Date('1940-01-01T00:00:00Z')
  const today = new Date()
  if (parsed < min || parsed > today) {
    return 'Date of birth cannot be in the future or before 1940.'
  }
  return null
}

export function validateMaxLength(label, maxLength, { required = false } = {}) {
  return (value) => {
    const cleaned = value.trim()
    if (required && !cleaned) return `${label} is required.`
    if (cleaned.length > maxLength) {
      return `${label} must be at most ${maxLength} characters.`
    }
    return null
  }
}

export function validateGraduationYear(value, { required = false } = {}) {
  const cleaned = String(value ?? '').trim()
  if (!cleaned) return required ? 'Graduation year is required.' : null
  if (!/^\d{4}$/.test(cleaned)) {
    return 'Enter a 4-digit graduation year.'
  }
  const year = Number(cleaned)
  if (year < GRADUATION_YEAR_MIN || year > GRADUATION_YEAR_MAX) {
    return `Graduation year must be between ${GRADUATION_YEAR_MIN} and ${GRADUATION_YEAR_MAX}.`
  }
  return null
}

export function validateOptionalUrl(label, value) {
  const cleaned = value.trim()
  if (!cleaned) return null
  if (cleaned.length > URL_MAX_LENGTH) {
    return `${label} must be at most ${URL_MAX_LENGTH} characters.`
  }
  try {
    const parsed = new URL(cleaned)
    if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') {
      return `${label} must start with http:// or https://.`
    }
  } catch {
    return `Enter a valid ${label} starting with https:// or http://.`
  }
  return null
}

export function parseTagList(value) {
  if (Array.isArray(value)) {
    return normalizeTagArray(value)
  }
  if (typeof value !== 'string') return []
  return normalizeTagArray(value.split(','))
}

function normalizeTagArray(rawItems) {
  const seen = new Set()
  const result = []
  for (const item of rawItems) {
    if (typeof item !== 'string') continue
    const trimmed = item.trim()
    if (!trimmed) continue
    const key = trimmed.toLowerCase()
    if (!seen.has(key)) {
      seen.add(key)
      result.push(trimmed)
    }
  }
  return result
}

export const PROFILE_COMPLETION_FIELDS = [
  { key: 'full_name', label: 'Full name' },
  { key: 'phone_number', label: 'Phone number' },
  { key: 'date_of_birth', label: 'Date of birth' },
  { key: 'college', label: 'College / University' },
  { key: 'degree', label: 'Degree' },
  { key: 'department', label: 'Department / Branch' },
  { key: 'academic_year', label: 'Academic year' },
  { key: 'semester', label: 'Semester' },
  { key: 'usn', label: 'USN / Registration number' },
  { key: 'graduation_year', label: 'Graduation year' },
  { key: 'career_objective', label: 'Career objective' },
  { key: 'career_interests', label: 'Career interests' },
  { key: 'technical_skills', label: 'Technical skills' },
  { key: 'programming_languages', label: 'Programming languages' },
  { key: 'specialization', label: 'Specialization' },
  { key: 'linkedin_url', label: 'LinkedIn profile' },
  { key: 'github_url', label: 'GitHub profile' },
]

export function computeProfileCompletion(profile) {
  if (!profile) return null
  const missing = []
  let done = 0

  for (const field of PROFILE_COMPLETION_FIELDS) {
    const val =
      field.key === 'college'
        ? profile.college ?? profile.college_name
        : profile[field.key]
    const filled = Array.isArray(val)
      ? val.length > 0
      : typeof val === 'string'
        ? Boolean(val.trim())
        : val !== null && val !== undefined && val !== ''
    if (filled) done += 1
    else missing.push(field.label)
  }

  const total = PROFILE_COMPLETION_FIELDS.length
  const percent =
    typeof profile.profile_completion === 'number' &&
    profile.profile_completion >= 0 &&
    profile.profile_completion <= 100
      ? profile.profile_completion
      : Math.round((done / total) * 100)

  return { done, total, percent, missing }
}
