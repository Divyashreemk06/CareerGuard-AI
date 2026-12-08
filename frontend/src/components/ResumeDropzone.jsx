import { useId, useState } from 'react'
import { RESUME_ACCEPT, describeResumeRules } from '../utils/resumeFile'

// File picker with drag and drop. It only reports what the user picked (as an array of Files);
// validation and uploading are handled by the parent. The real <input> stays in the page
// (visually hidden) so keyboard and screen-reader users can use it.
export default function ResumeDropzone({
  onFilesSelected,
  disabled = false,
  invalid = false,
  preferredFormat = null,
}) {
  const inputId = useId()
  const hintId = `${inputId}-hint`
  const [dragging, setDragging] = useState(false)

  function handleChange(event) {
    const files = Array.from(event.target.files ?? [])
    event.target.value = '' // lets the user pick the same file again after fixing it
    if (files.length > 0) onFilesSelected(files)
  }

  function handleDragOver(event) {
    event.preventDefault() // required, otherwise the browser opens the dropped file
    if (!disabled) setDragging(true)
  }

  function handleDragLeave(event) {
    if (!event.currentTarget.contains(event.relatedTarget)) setDragging(false)
  }

  function handleDrop(event) {
    event.preventDefault()
    setDragging(false)
    if (disabled) return
    const files = Array.from(event.dataTransfer?.files ?? [])
    if (files.length > 0) onFilesSelected(files)
  }

  let stateClasses = 'cursor-pointer bg-white hover:border-brand-500 hover:bg-brand-50'
  if (dragging) stateClasses = 'cursor-pointer border-brand-500 bg-brand-50'
  if (invalid) stateClasses = 'cursor-pointer border-red-400 bg-white hover:bg-red-50'
  if (disabled) stateClasses = 'cursor-not-allowed bg-gray-50 opacity-60'

  return (
    <label
      htmlFor={inputId}
      onDragOver={handleDragOver}
      onDragLeave={handleDragLeave}
      onDrop={handleDrop}
      className={`flex flex-col items-center justify-center gap-2 rounded-xl border-2 border-dashed px-4 py-8 text-center transition focus-within:ring-2 focus-within:ring-brand-500 focus-within:ring-offset-2 ${
        invalid || dragging ? '' : 'border-gray-300'
      } ${stateClasses}`}
    >
      <input
        id={inputId}
        type="file"
        accept={RESUME_ACCEPT}
        onChange={handleChange}
        disabled={disabled}
        aria-describedby={hintId}
        className="sr-only"
      />
      <svg
        viewBox="0 0 24 24"
        className="h-8 w-8 text-gray-400"
        fill="none"
        stroke="currentColor"
        strokeWidth="1.6"
        strokeLinecap="round"
        strokeLinejoin="round"
        aria-hidden="true"
      >
        <path d="M12 16V4m0 0-4 4m4-4 4 4" />
        <path d="M4 16v2a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-2" />
      </svg>
      <span className="text-sm font-medium text-gray-900">
        <span className="text-brand-600">Choose a file</span> or drag and drop it here
      </span>
      <span id={hintId} className="text-xs text-gray-500">
        {preferredFormat
          ? `Preferred format: ${preferredFormat.toUpperCase()} · ${describeResumeRules()}`
          : describeResumeRules()}
      </span>
    </label>
  )
}
