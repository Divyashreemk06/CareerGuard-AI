import { useEffect, useState } from 'react'
import { Plus, RefreshCw, Sparkles, X } from 'lucide-react'
import {
  extractResumeSkills,
  getResumeSkills,
  updateResumeSkills,
} from '../services/resume'
import { getApiErrorMessage } from '../utils/apiErrors'
import Alert from './Alert'
import SubmitButton from './SubmitButton'
import { Badge } from './ui'

const CATEGORIES = [
  { key: 'programming_languages', label: 'Programming Languages', placeholder: 'e.g., Python' },
  { key: 'frameworks', label: 'Frameworks & Libraries', placeholder: 'e.g., FastAPI' },
  { key: 'tools', label: 'Tools, Databases & Cloud', placeholder: 'e.g., PostgreSQL' },
  { key: 'competencies', label: 'Competencies', placeholder: 'e.g., REST APIs' },
  { key: 'technical_skills', label: 'Technical Skills Summary', placeholder: 'e.g., Docker' },
]

function emptyDraft() {
  return {
    programming_languages: [],
    frameworks: [],
    tools: [],
    competencies: [],
    technical_skills: [],
  }
}

function toDraft(skillsData) {
  return {
    programming_languages: Array.isArray(skillsData?.programming_languages)
      ? skillsData.programming_languages
      : [],
    frameworks: Array.isArray(skillsData?.frameworks) ? skillsData.frameworks : [],
    tools: Array.isArray(skillsData?.tools) ? skillsData.tools : [],
    competencies: Array.isArray(skillsData?.competencies) ? skillsData.competencies : [],
    technical_skills: Array.isArray(skillsData?.technical_skills)
      ? skillsData.technical_skills
      : [],
  }
}

export default function ResumeSkillsReview({ onApplyToProfile = null }) {
  const [skillsData, setSkillsData] = useState(null)
  const [draft, setDraft] = useState(emptyDraft)
  const [inputs, setInputs] = useState({})
  const [useGemini, setUseGemini] = useState(false)
  const [loading, setLoading] = useState(true)
  const [extracting, setExtracting] = useState(false)
  const [saving, setSaving] = useState(false)
  const [syncingProfile, setSyncingProfile] = useState(false)
  const [notice, setNotice] = useState(null)
  const [error, setError] = useState(null)

  useEffect(() => {
    const controller = new AbortController()
    setLoading(true)
    setError(null)
    getResumeSkills({ signal: controller.signal })
      .then((data) => {
        if (controller.signal.aborted) return
        setSkillsData(data)
        setDraft(toDraft(data))
      })
      .catch((err) => {
        if (controller.signal.aborted) return
        if (err?.status !== 404) {
          setError(getApiErrorMessage(err))
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false)
      })
    return () => controller.abort()
  }, [])

  async function handleExtract() {
    setExtracting(true)
    setError(null)
    setNotice(null)
    try {
      const data = await extractResumeSkills({ useGemini })
      setSkillsData(data)
      setDraft(toDraft(data))
      setNotice(
        data.gemini_enhanced
          ? 'Skills extracted from your private resume with grounded Gemini enhancement.'
          : 'Skills extracted deterministically from your private resume.',
      )
    } catch (err) {
      setError(getApiErrorMessage(err))
    } finally {
      setExtracting(false)
    }
  }

  function handleAddSkill(categoryKey) {
    const raw = (inputs[categoryKey] || '').trim()
    if (!raw) return
    setDraft((prev) => {
      const current = prev[categoryKey] || []
      if (current.some((item) => item.toLowerCase() === raw.toLowerCase())) return prev
      return { ...prev, [categoryKey]: [...current, raw] }
    })
    setInputs((prev) => ({ ...prev, [categoryKey]: '' }))
    setNotice(null)
  }

  function handleRemoveSkill(categoryKey, target) {
    setDraft((prev) => ({
      ...prev,
      [categoryKey]: (prev[categoryKey] || []).filter((item) => item !== target),
    }))
    setNotice(null)
  }

  async function handleSaveSkills() {
    setSaving(true)
    setError(null)
    setNotice(null)
    try {
      const saved = await updateResumeSkills(draft)
      setSkillsData(saved)
      setDraft(toDraft(saved))
      setNotice('Reviewed skills saved to your resume.')
    } catch (err) {
      setError(getApiErrorMessage(err))
    } finally {
      setSaving(false)
    }
  }

  async function handleSyncProfile() {
    if (!onApplyToProfile) return
    setSyncingProfile(true)
    setError(null)
    setNotice(null)
    try {
      await onApplyToProfile({
        technical_skills: draft.technical_skills,
        programming_languages: draft.programming_languages,
      })
      setNotice('Updated your profile technical skills and programming languages.')
    } catch (err) {
      setError(err instanceof Error ? err.message : getApiErrorMessage(err))
    } finally {
      setSyncingProfile(false)
    }
  }

  if (loading) {
    return (
      <div className="rounded-xl border border-slate-200 bg-slate-50/70 p-4 text-xs text-slate-500">
        Loading extracted resume skills…
      </div>
    )
  }

  return (
    <div className="space-y-4 rounded-xl border border-slate-200 bg-slate-50/60 p-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="text-sm font-semibold text-slate-900">Extracted Resume Skills</h3>
            {skillsData?.user_corrected ? (
              <Badge variant="teal">Reviewed &amp; Saved</Badge>
            ) : (
              <Badge variant="brand">
                {skillsData?.gemini_enhanced ? 'Deterministic + Gemini' : 'Deterministic'}
              </Badge>
            )}
          </div>
          <p className="mt-1 text-xs text-slate-500">
            Extracted securely from your private resume without inventing unlisted skills. Review,
            add, or remove items before saving.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={handleExtract}
            disabled={extracting || saving}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-60"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${extracting ? 'animate-spin' : ''}`} aria-hidden="true" />
            {extracting ? 'Extracting…' : 'Re-extract from Storage'}
          </button>
        </div>
      </div>

      {skillsData && (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-200/80 bg-white px-3 py-2 text-xs text-slate-600">
          <span className="inline-flex items-center gap-1.5">
            <Sparkles className="h-3.5 w-3.5 text-brand-600" aria-hidden="true" />
            {skillsData.gemini_configured
              ? 'Optional Gemini AI enhancement is configured on the backend.'
              : 'Gemini AI enhancement is optional (not configured on backend — deterministic extraction active).'}
          </span>
          {skillsData.gemini_configured && (
            <label className="inline-flex cursor-pointer items-center gap-1.5 font-medium text-slate-800">
              <input
                type="checkbox"
                checked={useGemini}
                onChange={(e) => setUseGemini(e.target.checked)}
                className="h-3.5 w-3.5 rounded border-slate-300 text-brand-600"
              />
              Use Gemini AI
            </label>
          )}
        </div>
      )}

      {skillsData?.persisted === false && (
        <Alert variant="warning">
          Skills were extracted, but database migration{' '}
          <code>20261208000001_resume_skills.sql</code> is required to save edits permanently.
        </Alert>
      )}
      {Array.isArray(skillsData?.notes) &&
        skillsData.notes.map((note, idx) => (
          <Alert key={idx} variant="info">
            {note}
          </Alert>
        ))}
      {notice && <Alert variant="success">{notice}</Alert>}
      {error && <Alert variant="error">{error}</Alert>}

      <div className="grid gap-3 md:grid-cols-2">
        {CATEGORIES.map((cat) => {
          const items = draft[cat.key] || []
          return (
            <div key={cat.key} className="rounded-lg border border-slate-200 bg-white p-3">
              <p className="text-xs font-semibold text-slate-800">{cat.label}</p>
              <div className="mt-2 flex flex-wrap gap-1.5">
                {items.length === 0 ? (
                  <span className="text-xs text-slate-400">None detected yet</span>
                ) : (
                  items.map((item) => (
                    <span
                      key={item}
                      className="inline-flex items-center gap-1 rounded-full border border-slate-200 bg-slate-50 px-2.5 py-0.5 text-xs font-medium text-slate-700"
                    >
                      {item}
                      <button
                        type="button"
                        onClick={() => handleRemoveSkill(cat.key, item)}
                        aria-label={`Remove ${item} from ${cat.label}`}
                        className="rounded-full p-0.5 text-slate-400 hover:bg-slate-200 hover:text-slate-700"
                      >
                        <X className="h-3 w-3" aria-hidden="true" />
                      </button>
                    </span>
                  ))
                )}
              </div>
              <div className="mt-2.5 flex gap-1.5">
                <input
                  type="text"
                  value={inputs[cat.key] || ''}
                  onChange={(e) =>
                    setInputs((prev) => ({ ...prev, [cat.key]: e.target.value }))
                  }
                  onKeyDown={(e) => {
                    if (e.key === 'Enter') {
                      e.preventDefault()
                      handleAddSkill(cat.key)
                    }
                  }}
                  placeholder={cat.placeholder}
                  aria-label={`Add skill to ${cat.label}`}
                  className="min-w-0 flex-1 rounded-lg border border-slate-300 px-2.5 py-1 text-xs text-slate-900 placeholder:text-slate-400 focus:border-brand-600 focus:outline-none"
                />
                <button
                  type="button"
                  onClick={() => handleAddSkill(cat.key)}
                  aria-label={`Add to ${cat.label}`}
                  className="inline-flex items-center gap-1 rounded-lg border border-slate-300 bg-white px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50"
                >
                  <Plus className="h-3 w-3" aria-hidden="true" />
                  Add
                </button>
              </div>
            </div>
          )
        })}
      </div>

      <div className="flex flex-wrap items-center justify-end gap-2 pt-1">
        {onApplyToProfile && (
          <button
            type="button"
            onClick={handleSyncProfile}
            disabled={syncingProfile || saving}
            className="rounded-lg border border-slate-300 bg-white px-3.5 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-60"
          >
            {syncingProfile ? 'Applying to profile…' : 'Sync Skills to Profile'}
          </button>
        )}
        <div className="w-44">
          <SubmitButton
            type="button"
            onClick={handleSaveSkills}
            loading={saving}
            loadingLabel="Saving skills…"
          >
            Save Corrected Skills
          </SubmitButton>
        </div>
      </div>
    </div>
  )
}
