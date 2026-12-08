import { useEffect, useState } from 'react'
import {
  BookOpen,
  Briefcase,
  CheckCircle2,
  Circle,
  Compass,
  Info,
  Layers,
  Map,
  RefreshCw,
  ScanSearch,
  ShieldCheck,
} from 'lucide-react'
import { Link } from 'react-router-dom'
import Alert from '../components/Alert'
import { Badge, Card, CardContent, CardDescription, CardHeader, CardTitle } from '../components/ui'
import { getDashboardSummary } from '../services/dashboard'
import { getProfile } from '../services/profile'
import { extractResumeSkills, getResumeSkills } from '../services/resume'
import { getApiErrorMessage } from '../utils/apiErrors'

const TRACKS = [
  {
    id: 'swe',
    title: 'Software Engineering Intern',
    focus: 'Backend APIs, data structures, version control & clean code',
    skills: [
      'Git & GitHub workflow',
      'Data structures & algorithms',
      'REST API design (FastAPI / Express)',
      'SQL & relational database basics',
      'Unit testing & debugging',
      'Deployed full-stack project',
    ],
    suggestions: [
      'Target official company career portals and college placement cells rather than mass WhatsApp job groups.',
      'Build 2–3 documented projects with live READMEs and clear architecture decisions.',
      'Verify internship offer letters against the recruiter’s official corporate email domain.',
    ],
  },
  {
    id: 'ml',
    title: 'Data Science & ML Intern',
    focus: 'Python, feature engineering, scikit-learn evaluation & reproducibility',
    skills: [
      'Python, NumPy & Pandas',
      'Scikit-learn pipelines & cross-validation',
      'Text / tabular preprocessing (TF-IDF)',
      'Precision, Recall & F1 evaluation',
      'SQL querying & data cleaning',
      'Model deployment via API',
    ],
    suggestions: [
      'Showcase evaluation metrics honestly alongside dataset splits and error analysis.',
      'Be cautious of "paid AI training bootcamps disguised as guaranteed internships".',
      'Keep reproducible notebooks and serialized artifacts separated from serving code.',
    ],
  },
  {
    id: 'frontend',
    title: 'Frontend / React Developer',
    focus: 'Component architecture, accessibility, state & API integration',
    skills: [
      'Semantic HTML & CSS / Tailwind',
      'React hooks & component state',
      'Client-side routing & protected views',
      'Form validation & API error handling',
      'Responsive mobile-first layouts',
      'Production bundling (Vite)',
    ],
    suggestions: [
      'Highlight real API-integrated applications instead of static UI clones.',
      'Never pay for "onboarding kits" or laptop deposits before an official HR contract.',
      'Cross-check recruiter LinkedIn profiles with the organization’s verified page.',
    ],
  },
]

const ROADMAP_STAGES = [
  {
    stage: 'Stage 1',
    title: 'Profile & Verification Readiness',
    items: [
      'Complete your CareerGuard profile (full name & college)',
      'Keep a clean, redacted resume without Aadhaar/PAN/bank details',
      'Set up a dedicated professional email for applications',
    ],
  },
  {
    stage: 'Stage 2',
    title: 'Skill-Gap Closure & Portfolio Proof',
    items: [
      'Select a target role track and identify missing core competencies',
      'Ship one end-to-end project with real error handling and documentation',
      'Practice explaining trade-offs clearly in technical interviews',
    ],
  },
  {
    stage: 'Stage 3',
    title: 'Safe Application Hygiene',
    items: [
      'Screen unfamiliar job or internship listings with CareerGuard AI first',
      'Reject postings asking for registration fees, security deposits, or OTPs',
      'Prefer official company domains over free email providers or Telegram links',
    ],
  },
  {
    stage: 'Stage 4',
    title: 'Interview & Offer Validation',
    items: [
      'Confirm structured technical/HR interviews rather than instant offer letters',
      'Verify corporate registration, office address, and official domain headers',
      'Report confirmed scam postings to help protect fellow students',
    ],
  },
]

function matchesTrackSkill(trackSkillLabel, resumeSkillTerms) {
  const label = trackSkillLabel.toLowerCase()
  return resumeSkillTerms.some((term) => {
    const t = String(term || '').trim().toLowerCase()
    if (!t || t.length < 2) return false
    return label.includes(t)
  })
}

export default function CareerRecommendationsPage() {
  const [selectedTrackId, setSelectedTrackId] = useState('swe')
  const [checkedSkills, setCheckedSkills] = useState({})
  const [profile, setProfile] = useState(null)
  const [summary, setSummary] = useState(null)
  const [resumeSkills, setResumeSkills] = useState(null)
  const [extractingSkills, setExtractingSkills] = useState(false)
  const [skillsError, setSkillsError] = useState(null)

  function applyExtractedSkillsToChecklist(skillsResp) {
    if (!skillsResp) return
    const allTerms = [
      ...(skillsResp.technical_skills || []),
      ...(skillsResp.programming_languages || []),
      ...(skillsResp.frameworks || []),
      ...(skillsResp.tools || []),
      ...(skillsResp.competencies || []),
    ]
    if (allTerms.length === 0) return
    setCheckedSkills((prev) => {
      const next = { ...prev }
      for (const item of TRACKS) {
        const trackMap = { ...(next[item.id] ?? {}) }
        for (const skill of item.skills) {
          if (matchesTrackSkill(skill, allTerms)) {
            trackMap[skill] = true
          }
        }
        next[item.id] = trackMap
      }
      return next
    })
  }

  useEffect(() => {
    let cancelled = false
    getProfile()
      .then((data) => {
        if (!cancelled) setProfile(data)
      })
      .catch(() => {})
    getDashboardSummary()
      .then((data) => {
        if (!cancelled) setSummary(data)
      })
      .catch(() => {})
    getResumeSkills()
      .then((data) => {
        if (!cancelled && data) {
          setResumeSkills(data)
          applyExtractedSkillsToChecklist(data)
        }
      })
      .catch(() => {})
    return () => {
      cancelled = true
    }
  }, [])

  async function handleRefreshResumeSkills() {
    setExtractingSkills(true)
    setSkillsError(null)
    try {
      const data = await extractResumeSkills({ useGemini: false })
      setResumeSkills(data)
      applyExtractedSkillsToChecklist(data)
    } catch (err) {
      setSkillsError(getApiErrorMessage(err))
    } finally {
      setExtractingSkills(false)
    }
  }

  const track = TRACKS.find((t) => t.id === selectedTrackId) ?? TRACKS[0]
  const trackChecked = checkedSkills[track.id] ?? {}
  const completedCount = track.skills.filter((s) => Boolean(trackChecked[s])).length
  const readinessPct = Math.round((completedCount / track.skills.length) * 100)
  const missingSkills = track.skills.filter((s) => !trackChecked[s])

  function toggleSkill(skill) {
    setCheckedSkills((prev) => ({
      ...prev,
      [track.id]: {
        ...(prev[track.id] ?? {}),
        [skill]: !prev[track.id]?.[skill],
      },
    }))
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-slate-900">
            Career Guide &amp; Learning Roadmap
          </h1>
          <p className="mt-1 text-sm text-slate-500">
            Interactive skill-gap self-assessment, safe career pathways, and structured preparation
            milestones.
          </p>
        </div>
        <Link
          to="/analyze"
          className="inline-flex items-center gap-2 self-start rounded-xl bg-brand-600 px-4 py-2.5 text-sm font-semibold text-white shadow-xs transition hover:bg-brand-700"
        >
          <ScanSearch className="h-4 w-4" aria-hidden="true" />
          Screen a posting
        </Link>
      </div>

      {skillsError && <Alert variant="error">{skillsError}</Alert>}

      {resumeSkills ? (
        <div className="rounded-2xl border border-teal-200 bg-teal-50/60 p-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <p className="text-sm font-semibold text-slate-900">
                Resume skills synced ({resumeSkills.file_name})
              </p>
              <p className="mt-0.5 text-xs text-slate-600">
                Matched extracted skills from your private resume against the roadmap tracks below
                {profile?.college ? ` · ${profile.college}` : ''}.{' '}
                <Link to="/profile" className="font-semibold text-brand-600 hover:underline">
                  Review or edit skills
                </Link>
              </p>
            </div>
            <button
              type="button"
              onClick={handleRefreshResumeSkills}
              disabled={extractingSkills}
              className="inline-flex items-center gap-1.5 rounded-xl border border-teal-300 bg-white px-3 py-1.5 text-xs font-semibold text-teal-800 hover:bg-teal-50 disabled:opacity-60"
            >
              <RefreshCw
                className={`h-3.5 w-3.5 ${extractingSkills ? 'animate-spin' : ''}`}
                aria-hidden="true"
              />
              {extractingSkills ? 'Extracting…' : 'Re-extract from Resume'}
            </button>
          </div>
          {resumeSkills.technical_skills?.length > 0 && (
            <div className="mt-3 flex flex-wrap gap-1.5">
              {resumeSkills.technical_skills.slice(0, 14).map((skill) => (
                <Badge key={skill} variant="teal">
                  {skill}
                </Badge>
              ))}
            </div>
          )}
        </div>
      ) : (
        <Alert variant="info">
          <span className="font-semibold">Resume skill extraction ready:</span> Upload your PDF or
          DOCX resume on your{' '}
          <Link to="/profile" className="font-semibold underline">
            Profile page
          </Link>{' '}
          to extract technical skills automatically, or use this checklist to assess your readiness
          {profile?.college ? ` (${profile.college})` : ''}.
        </Alert>
      )}

      {/* Track selector */}
      <div className="grid gap-3 md:grid-cols-3">
        {TRACKS.map((item) => {
          const active = item.id === track.id
          return (
            <button
              key={item.id}
              type="button"
              onClick={() => setSelectedTrackId(item.id)}
              className={`rounded-2xl border p-4 text-left transition focus:outline-none focus-visible:ring-2 focus-visible:ring-brand-500 ${
                active
                  ? 'border-brand-600 bg-brand-50/70 shadow-xs'
                  : 'border-slate-200/80 bg-white hover:border-slate-300'
              }`}
            >
              <div className="flex items-center justify-between gap-2">
                <Briefcase
                  className={`h-4 w-4 ${active ? 'text-brand-600' : 'text-slate-400'}`}
                  aria-hidden="true"
                />
                {active && <Badge variant="brand">Selected</Badge>}
              </div>
              <p className="mt-2.5 text-sm font-semibold text-slate-900">{item.title}</p>
              <p className="mt-1 text-xs text-slate-500">{item.focus}</p>
            </button>
          )
        })}
      </div>

      {/* Skill-Gap Presentation & Career Suggestions */}
      <div className="grid gap-6 lg:grid-cols-12">
        <Card className="lg:col-span-7">
          <CardHeader className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <CardTitle className="flex items-center gap-2">
                <Layers className="h-4 w-4 text-brand-600" aria-hidden="true" />
                Skill-gap self-assessment: {track.title}
              </CardTitle>
              <CardDescription>
                Check off skills you have already practised to highlight remaining gaps.
              </CardDescription>
            </div>
            <Badge variant={readinessPct === 100 ? 'low' : 'teal'}>
              {completedCount}/{track.skills.length} ({readinessPct}%)
            </Badge>
          </CardHeader>
          <CardContent className="space-y-5">
            <div className="h-2 overflow-hidden rounded-full bg-slate-100">
              <div
                className="h-full rounded-full bg-teal-600 transition-all"
                style={{ width: `${readinessPct}%` }}
              />
            </div>

            <ul className="grid gap-2.5 sm:grid-cols-2">
              {track.skills.map((skill) => {
                const checked = Boolean(trackChecked[skill])
                return (
                  <li key={skill}>
                    <button
                      type="button"
                      onClick={() => toggleSkill(skill)}
                      className={`flex w-full items-center gap-2.5 rounded-xl border p-3 text-left text-sm transition ${
                        checked
                          ? 'border-teal-600/40 bg-teal-50/70 text-slate-900'
                          : 'border-slate-200/80 bg-white text-slate-700 hover:border-slate-300'
                      }`}
                    >
                      {checked ? (
                        <CheckCircle2
                          className="h-4 w-4 shrink-0 text-teal-600"
                          aria-hidden="true"
                        />
                      ) : (
                        <Circle className="h-4 w-4 shrink-0 text-slate-300" aria-hidden="true" />
                      )}
                      <span>{skill}</span>
                    </button>
                  </li>
                )
              })}
            </ul>

            <div className="rounded-xl border border-slate-200/80 bg-slate-50/70 p-4">
              <p className="text-xs font-semibold uppercase tracking-wide text-slate-400">
                Priority focus gaps
              </p>
              {missingSkills.length === 0 ? (
                <p className="mt-1.5 text-sm font-medium text-emerald-700">
                  All core checklist skills marked complete for {track.title}.
                </p>
              ) : (
                <div className="mt-2 flex flex-wrap gap-2">
                  {missingSkills.map((gap) => (
                    <Badge key={gap} variant="medium">
                      {gap}
                    </Badge>
                  ))}
                </div>
              )}
            </div>
          </CardContent>
        </Card>

        <Card className="lg:col-span-5">
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              <Compass className="h-4 w-4 text-teal-600" aria-hidden="true" />
              Career suggestions
            </CardTitle>
            <CardDescription>
              Practical guidance for applying safely in this track.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            <ul className="space-y-3">
              {track.suggestions.map((tip) => (
                <li
                  key={tip}
                  className="flex items-start gap-2.5 rounded-xl border border-slate-200/80 bg-slate-50/60 p-3.5 text-sm text-slate-700"
                >
                  <ShieldCheck
                    className="mt-0.5 h-4 w-4 shrink-0 text-brand-600"
                    aria-hidden="true"
                  />
                  <span>{tip}</span>
                </li>
              ))}
            </ul>

            {summary && (
              <div className="rounded-xl border border-slate-200/80 bg-white p-3.5 text-xs text-slate-600">
                <p className="flex items-center gap-1.5 font-semibold text-slate-800">
                  <Info className="h-3.5 w-3.5 text-brand-600" aria-hidden="true" />
                  Your real verification activity
                </p>
                <p className="mt-1">
                  You have checked <strong>{summary.total_analyses}</strong>{' '}
                  {summary.total_analyses === 1 ? 'posting' : 'postings'} (
                  {summary.by_posting_type?.job ?? 0} jobs,{' '}
                  {summary.by_posting_type?.internship ?? 0} internships).
                </p>
              </div>
            )}
          </CardContent>
        </Card>
      </div>

      {/* Learning & Safety Roadmap */}
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2">
            <Map className="h-4 w-4 text-brand-600" aria-hidden="true" />
            Learning &amp; Safe Application Roadmap
          </CardTitle>
          <CardDescription>
            Step-by-step progression from profile readiness to verified job offers.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            {ROADMAP_STAGES.map((stage) => (
              <div
                key={stage.stage}
                className="flex flex-col justify-between rounded-2xl border border-slate-200/80 bg-slate-50/60 p-4"
              >
                <div>
                  <Badge variant="brand">{stage.stage}</Badge>
                  <h3 className="mt-3 text-sm font-semibold text-slate-900">{stage.title}</h3>
                  <ul className="mt-3 space-y-2 text-xs text-slate-600">
                    {stage.items.map((item) => (
                      <li key={item} className="flex items-start gap-2">
                        <BookOpen
                          className="mt-0.5 h-3.5 w-3.5 shrink-0 text-teal-600"
                          aria-hidden="true"
                        />
                        <span>{item}</span>
                      </li>
                    ))}
                  </ul>
                </div>
              </div>
            ))}
          </div>
        </CardContent>
      </Card>
    </div>
  )
}
