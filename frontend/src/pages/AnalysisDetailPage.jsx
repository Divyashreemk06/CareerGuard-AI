import { useEffect, useState } from 'react'
import {
  AlertTriangle,
  ArrowLeft,
  CheckCircle2,
  ExternalLink,
  Flag,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  ThumbsDown,
  ThumbsUp,
  Trash2,
} from 'lucide-react'
import { Link, useLocation, useNavigate, useParams } from 'react-router-dom'
import Alert from '../components/Alert'
import Spinner from '../components/Spinner'
import {
  Badge,
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
  Modal,
  Skeleton,
} from '../components/ui'
import { useOptionalUserData } from '../context/UserDataContext'
import {
  deleteAnalysis,
  getAnalysis,
  retryAnalysisExplanation,
  upsertAnalysisFeedback,
} from '../services/analyses'
import { getApiErrorMessage } from '../utils/apiErrors'
import { formatDateTime, formatRiskScorePercent, getMlRiskScore } from '../utils/format'

const RISK_BAR_COLORS = {
  low: 'bg-emerald-500',
  medium: 'bg-amber-500',
  high: 'bg-rose-500',
}

export default function AnalysisDetailPage() {
  const { id } = useParams()
  const location = useLocation()
  const navigate = useNavigate()
  const userData = useOptionalUserData()
  const preferredRiskDisplay =
    userData?.settings?.job_detection_preferences?.default_risk_display ?? 'detailed'

  const initialAnalysis = location.state?.analysis ?? null
  const [analysis, setAnalysis] = useState(
    initialAnalysis && initialAnalysis.id === id ? initialAnalysis : null,
  )
  const [showDetailed, setShowDetailed] = useState(preferredRiskDisplay !== 'compact')
  const [userToggledDisplay, setUserToggledDisplay] = useState(false)

  useEffect(() => {
    if (!userToggledDisplay) {
      setShowDetailed(preferredRiskDisplay !== 'compact')
    }
  }, [preferredRiskDisplay, userToggledDisplay])
  const [loading, setLoading] = useState(!analysis)
  const [error, setError] = useState(null)
  const [reloadKey, setReloadKey] = useState(0)

  const [retryingExp, setRetryingExp] = useState(false)
  const [expError, setExpError] = useState(null)

  const [feedbackCorrect, setFeedbackCorrect] = useState(
    analysis?.feedback?.is_correct ?? null,
  )
  const [feedbackComment, setFeedbackComment] = useState(
    analysis?.feedback?.comment ?? '',
  )
  const [savingFeedback, setSavingFeedback] = useState(false)
  const [feedbackNotice, setFeedbackNotice] = useState(null)
  const [feedbackError, setFeedbackError] = useState(null)

  const [deleteOpen, setDeleteOpen] = useState(false)
  const [deleting, setDeleting] = useState(false)
  const [deleteError, setDeleteError] = useState(null)

  useEffect(() => {
    if (initialAnalysis && initialAnalysis.id === id && reloadKey === 0) {
      setLoading(false)
      return undefined
    }

    let cancelled = false
    setLoading(true)
    setError(null)

    getAnalysis(id)
      .then((data) => {
        if (cancelled) return
        setAnalysis(data)
        setFeedbackCorrect(data.feedback?.is_correct ?? null)
        setFeedbackComment(data.feedback?.comment ?? '')
      })
      .catch((err) => {
        if (!cancelled) setError(getApiErrorMessage(err))
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })

    return () => {
      cancelled = true
    }
  }, [id, reloadKey, initialAnalysis])

  async function handleRetryExplanation() {
    setRetryingExp(true)
    setExpError(null)
    try {
      const response = await retryAnalysisExplanation(id)
      setAnalysis((prev) => (prev ? { ...prev, explanation: response.explanation } : prev))
    } catch (err) {
      setExpError(getApiErrorMessage(err))
    } finally {
      setRetryingExp(false)
    }
  }

  async function handleSubmitFeedback(event) {
    event.preventDefault()
    if (feedbackCorrect === null) {
      setFeedbackError('Choose whether the analysis matched what you found.')
      return
    }

    const trimmedComment = feedbackComment.trim()
    if (trimmedComment.length > 1000) {
      setFeedbackError('Comment must be at most 1,000 characters.')
      return
    }

    setSavingFeedback(true)
    setFeedbackError(null)
    setFeedbackNotice(null)
    try {
      const saved = await upsertAnalysisFeedback(id, {
        is_correct: feedbackCorrect,
        comment: trimmedComment || null,
      })
      setAnalysis((prev) => (prev ? { ...prev, feedback: saved } : prev))
      setFeedbackNotice('Thank you! Your feedback has been saved.')
    } catch (err) {
      setFeedbackError(getApiErrorMessage(err))
    } finally {
      setSavingFeedback(false)
    }
  }

  async function handleConfirmDelete() {
    setDeleting(true)
    setDeleteError(null)
    try {
      await deleteAnalysis(id)
      setDeleteOpen(false)
      navigate('/analyses', { replace: true })
    } catch (err) {
      setDeleteError(getApiErrorMessage(err))
      setDeleting(false)
    }
  }

  if (loading) {
    return (
      <div role="status" aria-busy="true" className="space-y-6">
        <span className="sr-only">Loading analysis report…</span>
        <Skeleton className="h-5 w-36" />
        <Card>
          <CardContent className="space-y-4">
            <Skeleton className="h-8 w-2/3" />
            <Skeleton className="h-4 w-1/3" />
            <Skeleton className="h-24 w-full" />
          </CardContent>
        </Card>
      </div>
    )
  }

  if (error || !analysis) {
    return (
      <div className="space-y-4">
        <Link
          to="/analyses"
          className="inline-flex items-center gap-1.5 text-sm font-medium text-brand-600 hover:text-brand-700"
        >
          <ArrowLeft className="h-4 w-4" aria-hidden="true" />
          Back to Analysis History
        </Link>
        <Alert variant="error">{error || 'Analysis could not be found.'}</Alert>
        <button
          type="button"
          onClick={() => setReloadKey((k) => k + 1)}
          className="rounded-xl border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
        >
          Try again
        </button>
      </div>
    )
  }

  const mlRiskScore = getMlRiskScore(analysis.ml_result) ?? 0
  const riskScorePct = Math.round(
    Math.min(Math.max(mlRiskScore, 0), 1) * 100,
  )
  const isFake = analysis.ml_result.label === 'fake'
  const isSavedToHistory = analysis.saved_to_history !== false
  const reportLinkParams = new URLSearchParams()
  if (isSavedToHistory) reportLinkParams.set('analysis_id', analysis.id)
  if (analysis.company_name) reportLinkParams.set('company_name', analysis.company_name)
  if (analysis.posting_url) reportLinkParams.set('posting_url', analysis.posting_url)

  return (
    <div className="space-y-6">
      {/* Top breadcrumb & actions */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <Link
          to="/analyses"
          className="inline-flex items-center gap-1.5 text-sm font-medium text-slate-600 transition hover:text-slate-900"
        >
          <ArrowLeft className="h-4 w-4" aria-hidden="true" />
          Back to history
        </Link>

        <div className="flex flex-wrap items-center gap-2.5">
          <button
            type="button"
            onClick={() => {
              setUserToggledDisplay(true)
              setShowDetailed((prev) => !prev)
            }}
            className="inline-flex items-center gap-1.5 rounded-xl border border-slate-300 bg-white px-3.5 py-2 text-xs font-semibold text-slate-700 transition hover:bg-slate-50 sm:text-sm"
          >
            {showDetailed ? 'Compact view' : 'Detailed view'}
          </button>
          <Link
            to={`/reports?${reportLinkParams.toString()}`}
            className="inline-flex items-center gap-1.5 rounded-xl border border-slate-300 bg-white px-3.5 py-2 text-xs font-semibold text-slate-700 transition hover:bg-slate-50 sm:text-sm"
          >
            <Flag className="h-4 w-4 text-amber-600" aria-hidden="true" />
            Report posting
          </Link>
          {isSavedToHistory && (
            <button
              type="button"
              onClick={() => setDeleteOpen(true)}
              className="inline-flex items-center gap-1.5 rounded-xl border border-rose-200 bg-rose-50 px-3.5 py-2 text-xs font-semibold text-rose-700 transition hover:bg-rose-100 sm:text-sm"
            >
              <Trash2 className="h-4 w-4" aria-hidden="true" />
              Delete
            </button>
          )}
        </div>
      </div>

      {!isSavedToHistory && (
        <Alert variant="info">
          This analysis was not saved to your Analysis History because automatic history saving is
          disabled in your Job Detection Settings.
        </Alert>
      )}

      {/* Verdict & Risk Score Card */}
      <Card>
        <CardContent className="space-y-6 p-6">
          <div className="flex flex-col gap-4 border-b border-slate-100 pb-5 sm:flex-row sm:items-start sm:justify-between">
            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-2">
                <Badge variant="neutral" className="capitalize">
                  {analysis.posting_type}
                </Badge>
                <Badge variant={analysis.risk_level} dot className="capitalize">
                  {analysis.risk_level} risk
                </Badge>
                <Badge variant={isFake ? 'high' : 'low'}>
                  {isFake ? 'ML: Fake / Fraudulent' : 'ML: Legitimate'}
                </Badge>
              </div>
              <h1 className="mt-3 text-2xl font-semibold tracking-tight text-slate-900">
                {analysis.job_title}
              </h1>
              <p className="mt-1 text-sm text-slate-500">
                {analysis.company_name || 'Company not specified'}
                {analysis.location ? ` · ${analysis.location}` : ''}
                {analysis.salary_text ? ` · ${analysis.salary_text}` : ''}
                {analysis.created_at ? ` · Analysed ${formatDateTime(analysis.created_at)}` : ''}
              </p>
            </div>

            <div className="flex shrink-0 items-center gap-3 rounded-2xl border border-slate-200/80 bg-slate-50/80 px-4 py-3">
              {isFake || analysis.risk_level === 'high' ? (
                <ShieldAlert className="h-8 w-8 text-rose-600" aria-hidden="true" />
              ) : (
                <ShieldCheck className="h-8 w-8 text-emerald-600" aria-hidden="true" />
              )}
              <div>
                <p className="text-xs font-medium text-slate-500">ML risk score</p>
                <p className="font-mono text-2xl font-bold text-slate-900">
                  {formatRiskScorePercent(mlRiskScore)}
                </p>
                <p className="mt-0.5 max-w-[190px] text-[11px] leading-snug text-slate-500">
                  Uncalibrated SVM decision-margin score, not a statistical fraud probability.
                </p>
              </div>
            </div>
          </div>

          {/* Risk Score Visualization */}
          <div>
            <div className="flex items-center justify-between text-xs font-medium text-slate-600">
              <span>Risk score meter (uncalibrated SVM margin)</span>
              <span className="font-mono text-slate-500">
                Model: {analysis.ml_result.model_version}
              </span>
            </div>
            <div
              className="mt-2 h-3 w-full overflow-hidden rounded-full bg-slate-100 ring-1 ring-inset ring-slate-200"
              role="progressbar"
              aria-valuenow={riskScorePct}
              aria-valuemin={0}
              aria-valuemax={100}
              aria-label="ML risk score percentage"
            >
              <div
                className={`h-full rounded-full transition-all duration-300 ${
                  RISK_BAR_COLORS[analysis.risk_level] ?? 'bg-brand-600'
                }`}
                style={{ width: `${Math.max(riskScorePct, 2)}%` }}
              />
            </div>
            <div className="mt-1.5 flex justify-between font-mono text-[11px] text-slate-400">
              <span>0% (Low)</span>
              <span>50%</span>
              <span>100% (High)</span>
            </div>
          </div>
        </CardContent>
      </Card>

      {!showDetailed && (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-slate-200 bg-slate-50 px-4 py-3 text-xs text-slate-600">
          <span>
            <strong className="text-slate-900">Compact display mode:</strong> showing the ML verdict
            and uncalibrated ML risk score meter first.
          </span>
          <button
            type="button"
            onClick={() => {
              setUserToggledDisplay(true)
              setShowDetailed(true)
            }}
            className="font-semibold text-brand-600 hover:underline"
          >
            Show full breakdown
          </button>
        </div>
      )}

      {showDetailed && (
      <div className="grid gap-6 lg:grid-cols-12">
        {/* Red Flags & Reasons */}
        <Card className="lg:col-span-6">
          <CardHeader>
            <CardTitle>Red flags &amp; things to check</CardTitle>
            <CardDescription>
              Deterministic heuristic checks on the posting text. These highlight potential risks
              to verify, not definitive proof.
            </CardDescription>
          </CardHeader>
          <CardContent>
            {analysis.red_flags.length === 0 ? (
              <div className="flex items-start gap-3 rounded-xl border border-emerald-200 bg-emerald-50/70 p-4 text-sm text-emerald-900">
                <CheckCircle2 className="mt-0.5 h-5 w-5 shrink-0 text-emerald-600" aria-hidden="true" />
                <div>
                  <p className="font-semibold">No heuristic red flags detected</p>
                  <p className="mt-0.5 text-xs text-emerald-800">
                    Still verify the employer’s official domain and interview process before
                    applying.
                  </p>
                </div>
              </div>
            ) : (
              <ul className="space-y-3">
                {analysis.red_flags.map((flag) => (
                  <li
                    key={flag.code}
                    className="rounded-xl border border-slate-200/80 bg-slate-50/60 p-4"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <Badge variant={flag.severity} dot className="capitalize">
                        {flag.severity} severity
                      </Badge>
                      <code className="font-mono text-[11px] text-slate-500">{flag.code}</code>
                    </div>
                    <p className="mt-2 text-sm font-medium text-slate-900">{flag.message}</p>
                    {flag.evidence && (
                      <p className="mt-2 rounded-lg border border-slate-200 bg-white px-3 py-1.5 font-mono text-xs text-slate-600">
                        Matched: “{flag.evidence}”
                      </p>
                    )}
                  </li>
                ))}
              </ul>
            )}
          </CardContent>
        </Card>

        {/* Explainable Results & Recommended Precautions */}
        <Card className="lg:col-span-6">
          <CardHeader className="flex items-start justify-between gap-3">
            <div>
              <CardTitle className="flex items-center gap-2">
                <Sparkles className="h-4 w-4 text-teal-600" aria-hidden="true" />
                AI Explanation &amp; Precautions
              </CardTitle>
              <CardDescription>
                Plain-language summary generated independently from the ML/rule verdict.
              </CardDescription>
            </div>
            <Badge
              variant={
                analysis.explanation.status === 'completed'
                  ? 'teal'
                  : analysis.explanation.status === 'failed'
                    ? 'high'
                    : 'neutral'
              }
              className="capitalize"
            >
              {analysis.explanation.status}
            </Badge>
          </CardHeader>
          <CardContent className="space-y-4">
            {expError && <Alert variant="error">{expError}</Alert>}

            {analysis.explanation.status === 'completed' ? (
              <>
                {analysis.explanation.summary && (
                  <div className="rounded-xl border border-slate-200/80 bg-slate-50/70 p-4 text-sm leading-relaxed text-slate-700">
                    {analysis.explanation.summary}
                  </div>
                )}

                <div>
                  <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-400">
                    Recommended precautions
                  </h3>
                  {analysis.explanation.recommendations.length > 0 ? (
                    <ul className="mt-2.5 space-y-2">
                      {analysis.explanation.recommendations.map((rec, idx) => (
                        <li
                          key={`${idx}-${rec.slice(0, 20)}`}
                          className="flex items-start gap-2.5 text-sm text-slate-700"
                        >
                          <CheckCircle2
                            className="mt-0.5 h-4 w-4 shrink-0 text-teal-600"
                            aria-hidden="true"
                          />
                          <span>{rec}</span>
                        </li>
                      ))}
                    </ul>
                  ) : (
                    <p className="mt-2 text-sm text-slate-500">
                      No additional precautions returned.
                    </p>
                  )}
                </div>
              </>
            ) : (
              <div className="space-y-4">
                <Alert variant={analysis.explanation.status === 'failed' ? 'error' : 'info'}>
                  {analysis.explanation.status === 'failed'
                    ? 'The AI explanation request timed out or failed. Your ML score and red flags are still saved.'
                    : analysis.explanation.status === 'skipped'
                      ? 'AI explanation was skipped because Gemini explanations are not currently enabled on the backend.'
                      : 'AI explanation is still pending.'}
                </Alert>

                {isSavedToHistory &&
                  (analysis.explanation.status === 'failed' ||
                    analysis.explanation.status === 'skipped') && (
                  <button
                    type="button"
                    onClick={handleRetryExplanation}
                    disabled={retryingExp}
                    className="inline-flex items-center gap-2 rounded-xl border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-700 transition hover:bg-slate-50 disabled:opacity-60"
                  >
                    {retryingExp ? (
                      <Spinner className="h-4 w-4" />
                    ) : (
                      <RefreshCw className="h-4 w-4" aria-hidden="true" />
                    )}
                    {retryingExp ? 'Generating explanation…' : 'Retry AI explanation'}
                  </button>
                )}
              </div>
            )}
          </CardContent>
        </Card>
      </div>
      )}

      {/* Feedback & Submitted Posting Snapshot */}
      {showDetailed && (
      <div className="grid gap-6 lg:grid-cols-12">
        {isSavedToHistory && (
        <Card className="lg:col-span-5">
          <CardHeader>
            <CardTitle>Was this analysis helpful?</CardTitle>
            <CardDescription>
              Your feedback helps improve future model evaluations.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <form onSubmit={handleSubmitFeedback} className="space-y-4">
              {feedbackNotice && <Alert variant="success">{feedbackNotice}</Alert>}
              {feedbackError && <Alert variant="error">{feedbackError}</Alert>}

              <div className="grid grid-cols-2 gap-3">
                <button
                  type="button"
                  onClick={() => {
                    setFeedbackCorrect(true)
                    setFeedbackError(null)
                    setFeedbackNotice(null)
                  }}
                  className={`flex items-center justify-center gap-2 rounded-xl border px-3 py-2.5 text-sm font-medium transition ${
                    feedbackCorrect === true
                      ? 'border-emerald-600 bg-emerald-50 text-emerald-700'
                      : 'border-slate-300 bg-white text-slate-700 hover:bg-slate-50'
                  }`}
                >
                  <ThumbsUp className="h-4 w-4" aria-hidden="true" />
                  Yes, accurate
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setFeedbackCorrect(false)
                    setFeedbackError(null)
                    setFeedbackNotice(null)
                  }}
                  className={`flex items-center justify-center gap-2 rounded-xl border px-3 py-2.5 text-sm font-medium transition ${
                    feedbackCorrect === false
                      ? 'border-rose-600 bg-rose-50 text-rose-700'
                      : 'border-slate-300 bg-white text-slate-700 hover:bg-slate-50'
                  }`}
                >
                  <ThumbsDown className="h-4 w-4" aria-hidden="true" />
                  Inaccurate
                </button>
              </div>

              <div>
                <label htmlFor="feedback-comment" className="block text-sm font-medium text-slate-700">
                  Optional note
                </label>
                <textarea
                  id="feedback-comment"
                  rows={3}
                  maxLength={1000}
                  value={feedbackComment}
                  onChange={(e) => setFeedbackComment(e.target.value)}
                  placeholder="Share context (e.g. verified on company's official career portal)…"
                  className="mt-1.5 block w-full rounded-xl border border-slate-300 bg-white px-3.5 py-2 text-sm text-slate-900 placeholder:text-slate-400 focus:border-brand-600 focus:outline-none focus:ring-2 focus:ring-brand-100"
                />
              </div>

              <button
                type="submit"
                disabled={savingFeedback}
                className="inline-flex w-full items-center justify-center gap-2 rounded-xl bg-navy-900 px-4 py-2.5 text-sm font-semibold text-white transition hover:bg-navy-800 disabled:opacity-60"
              >
                {savingFeedback && <Spinner className="h-4 w-4" />}
                {savingFeedback ? 'Saving feedback…' : 'Save feedback'}
              </button>
            </form>
          </CardContent>
        </Card>
        )}

        <Card className={isSavedToHistory ? 'lg:col-span-7' : 'lg:col-span-12'}>
          <CardHeader>
            <CardTitle>Submitted posting snapshot</CardTitle>
            <CardDescription>Exact text and contact details evaluated.</CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            <dl className="grid gap-3 text-sm sm:grid-cols-2">
              <div>
                <dt className="text-xs font-medium uppercase tracking-wide text-slate-400">
                  Contact email
                </dt>
                <dd className="mt-0.5 text-slate-800">{analysis.contact_email || '—'}</dd>
              </div>
              <div>
                <dt className="text-xs font-medium uppercase tracking-wide text-slate-400">
                  Contact phone
                </dt>
                <dd className="mt-0.5 text-slate-800">{analysis.contact_phone || '—'}</dd>
              </div>
              <div className="sm:col-span-2">
                <dt className="text-xs font-medium uppercase tracking-wide text-slate-400">
                  Posting URL
                </dt>
                <dd className="mt-0.5 break-all text-slate-800">
                  {analysis.posting_url ? (
                    <a
                      href={analysis.posting_url}
                      target="_blank"
                      rel="noreferrer noopener"
                      className="inline-flex items-center gap-1 text-brand-600 hover:underline"
                    >
                      {analysis.posting_url}
                      <ExternalLink className="h-3.5 w-3.5" aria-hidden="true" />
                    </a>
                  ) : (
                    '—'
                  )}
                </dd>
              </div>
            </dl>

            <div>
              <p className="text-xs font-medium uppercase tracking-wide text-slate-400">
                Description
              </p>
              <div className="mt-1.5 max-h-56 overflow-y-auto whitespace-pre-wrap rounded-xl border border-slate-200/80 bg-slate-50/70 p-3.5 text-xs leading-relaxed text-slate-700">
                {analysis.description}
              </div>
            </div>
          </CardContent>
        </Card>
      </div>
      )}

      <div className="flex items-start gap-2.5 rounded-xl border border-slate-200/80 bg-white px-4 py-3 text-xs leading-relaxed text-slate-500">
        <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-500" aria-hidden="true" />
        <p>
          CareerGuard AI is a decision-support tool. It cannot guarantee that a posting is genuine
          or fake; always verify employers independently.
        </p>
      </div>

      <Modal
        open={deleteOpen}
        onClose={() => !deleting && setDeleteOpen(false)}
        title="Delete this analysis?"
        description="This permanently removes the analysis, its red flags, and your feedback. Linked reports will remain."
        footer={
          <>
            <button
              type="button"
              disabled={deleting}
              onClick={() => setDeleteOpen(false)}
              className="rounded-xl border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
            >
              Cancel
            </button>
            <button
              type="button"
              disabled={deleting}
              onClick={handleConfirmDelete}
              className="inline-flex items-center justify-center gap-2 rounded-xl bg-rose-600 px-4 py-2 text-sm font-semibold text-white hover:bg-rose-700 disabled:opacity-60"
            >
              {deleting && <Spinner className="h-4 w-4" />}
              {deleting ? 'Deleting…' : 'Delete analysis'}
            </button>
          </>
        }
      >
        {deleteError && <Alert variant="error">{deleteError}</Alert>}
      </Modal>
    </div>
  )
}
