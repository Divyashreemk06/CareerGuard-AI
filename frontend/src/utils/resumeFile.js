// Client-side checks for a resume file before it is sent anywhere.
//
// NOTE: Resume upload is NOT defined in PROJECT_SPEC.md, API_CONTRACT.md or DATABASE_SCHEMA.md,
// so the limits below are frontend defaults, not contract values. When the backend defines its
// own rules, update these constants to match. These checks only improve the user experience;
// the server must validate the file again.

export const RESUME_MAX_SIZE_BYTES = 5 * 1024 * 1024 // 5 MB

const DOCX_MIME = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'

export const RESUME_ALLOWED_TYPES = [
  { extension: '.pdf', mime: 'application/pdf', label: 'PDF' },
  { extension: '.docx', mime: DOCX_MIME, label: 'DOCX' },
]

// Value for <input type="file" accept="...">
export const RESUME_ACCEPT = RESUME_ALLOWED_TYPES.flatMap((t) => [t.extension, t.mime]).join(',')

// Human-readable summary, e.g. "PDF or DOCX, up to 5 MB".
export function describeResumeRules() {
  const types = RESUME_ALLOWED_TYPES.map((t) => t.label).join(' or ')
  return `${types}, up to ${formatFileSize(RESUME_MAX_SIZE_BYTES)}`
}

export function formatFileSize(bytes) {
  if (!Number.isFinite(bytes) || bytes < 0) return ''
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`
  // Rounded up so a file just over the limit never shows as exactly the limit.
  const mb = Math.ceil((bytes / (1024 * 1024)) * 10) / 10
  return `${Number.isInteger(mb) ? mb : mb.toFixed(1)} MB`
}

// Returns an error message, or null when the file is acceptable.
export function validateResumeFile(file) {
  if (!file) return 'Choose a file to upload.'

  const name = (file.name || '').toLowerCase()
  const allowedByExtension = RESUME_ALLOWED_TYPES.some((t) => name.endsWith(t.extension))
  if (!allowedByExtension) {
    return `Unsupported file type. Upload a ${RESUME_ALLOWED_TYPES.map((t) => t.label).join(' or ')} file.`
  }

  // Some systems report an empty MIME type, so only reject a type that is present and wrong.
  if (file.type && !RESUME_ALLOWED_TYPES.some((t) => t.mime === file.type)) {
    return `This file does not look like a valid ${RESUME_ALLOWED_TYPES.map((t) => t.label).join(' or ')} document.`
  }

  if (file.size === 0) return 'This file is empty.'
  if (file.size > RESUME_MAX_SIZE_BYTES) {
    return `File is too large (${formatFileSize(file.size)}). The limit is ${formatFileSize(RESUME_MAX_SIZE_BYTES)}.`
  }

  return null
}
