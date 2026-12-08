import { useEffect, useState } from 'react'
import { ArrowLeft, ArrowRight, Flag, Plus, ShieldAlert } from 'lucide-react'
import { useSearchParams } from 'react-router-dom'
import Alert from '../components/Alert'
import FormField from '../components/FormField'
import SubmitButton from '../components/SubmitButton'
import {
  Badge,
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
  EmptyState,
  Skeleton,
} from '../components/ui'
import { ApiError } from '../services/api'
import { createReport, listReports } from '../services/reports'
import { getApiErrorMessage } from '../utils/apiErrors'
import { formatDate } from '../utils/format'

const REASONS = [
  { value: 'upfront_fee', label: 'Upfront registration / training fee' },
  { value: 'impersonating_company', label: 'Impersonating a real company' },
  { value: 'fake_offer_letter', label: 'Fake offer letter' },
  { value: 'personal_data_theft', label: 'Personal data / OTP / Aadhaar theft' },
  { value: 'suspicious_contact', label: 'Suspicious recruiter contact' },
  { value: 'other', label: 'Other' },
]

const STATUS_VARIANTS = {
  pending: 'medium',
  under_review: 'brand',
  verified: 'low',
  rejected: 'high',
}

export default function ReportsPage() {
  const [searchParams] = useSearchParams()
  const prefilledAnalysisId = searchParams.get('analysis_id') || ''
  const prefilledCompany = searchParams.get('company_name') || ''
  const prefilledUrl = searchParams.get('posting_url') || ''

  const [showForm, setShowForm] = useState(Boolean(prefilledAnalysisId))
  const [analysisId, setAnalysisId] = useState(prefilledAnalysisId)
  const [companyName, setCompanyName] = useState(prefilledCompany)
  const [postingUrl, setPostingUrl] = useState(prefilledUrl)
  const [reason, setReason] = useState('upfront_fee')
  const [description, setDescription] = useState('')
  const [formErrors, setFormErrors] = useState({})
  const [submitError, setSubmitError] = useState(null)
  const [submitSuccess, setSubmitSuccess] = useState(null)
  const [submitting, setSubmitting] = useState(false)

  const [statusFilter, setStatusFilter] = useState('')
  const [page, setPage] = useState(1)
  const [data, setData] = useState(null)
  const [loading, setLoading] = useState(true)
  const [loadError, setLoadError] = useState(null)
  const [reloadKey, setReloadKey] = useState(0)

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setLoadError(null)

    listReports({ page, page_size: 10, status: statusFilter || undefined })
      .then((res) => {
        if (!cancelled) setData(res)
      })
      .catch((err) => {
        if (!cancelled) setLoadError(getApiErrorMessage(err))
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })

    return () => {
      cancelled = true
    }
  }, [page, statusFilter, reloadKey])

  async function handleSubmit(event) {
    event.preventDefault()
    const nextErrors = {}
    const cleanCompany = companyName.trim()
    const cleanUrl = postingUrl.trim()
    const cleanAnalysisId = analysisId.trim()
    const cleanDesc = description.trim()

    if (!cleanAnalysisId && !cleanCompany && !cleanUrl) {
      nextErrors.company_name = 'Provide an analysis ID, company name, or posting URL.'
    }
    if (cleanDesc.length < 10) {
      nextErrors.description = 'Description must be at least 10 characters.'
    } else if (cleanDesc.length > 2000) {
      nextErrors.description = 'Description must be at most 2,000 characters.'
    }

    setFormErrors(nextErrors)
    if (Object.keys(nextErrors).length > 0) return

    setSubmitError(null)
    setSubmitSuccess(null)
    setSubmitting(true)

    try {
      await createReport({
        analysis_id: cleanAnalysisId || null,
        company_name: cleanCompany || null,
        posting_url: cleanUrl || null,
        reason,
        description: cleanDesc,
      })
      setSubmitSuccess('Your report has been submitted for review.')
      setDescription('')
      setShowForm(false)
      setPage(1)
      setReloadKey((k) => k + 1)
    } catch (err) {
      if (err instanceof ApiError && err.status === 422 && Array.isArray(err.details)) {
        const fieldErrors = {}
        err.details.forEach(({ field, message }) => {
          fieldErrors[field] = message
        })
        setFormErrors(fieldErrors)
      } else {
        setSubmitError(getApiErrorMessage(err))
      }
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-slate-900">
            Suspicious Posting Reports
          </h1>
          <p className="mt-1 text-sm text-slate-500">
            Report fraudulent recruiters or postings and track admin review status.
          </p>
        </div>
        <button
          type="button"
          onClick={() => {
            setShowForm((prev) => !prev)
            setSubmitError(null)
            setSubmitSuccess(null)
          }}
          className="inline-flex items-center gap-2 self-start rounded-xl bg-brand-600 px-4 py-2.5 text-sm font-semibold text-white shadow-xs transition hover:bg-brand-700"
        >
          <Plus className="h-4 w-4" aria-hidden="true" />
          {showForm ? 'Hide report form' : 'Submit report'}
        </button>
      </div>

      {submitSuccess && <Alert variant="success">{submitSuccess}</Alert>}

      {showForm && (
        <Card>
          <CardHeader>
            <CardTitle>Report a suspicious posting</CardTitle>
            <CardDescription>
              At least one of Analysis ID, Company name, or Posting URL is required.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <form onSubmit={handleSubmit} noValidate className="space-y-4">
              {submitError && <Alert variant="error">{submitError}</Alert>}

              <div className="grid gap-4 sm:grid-cols-2">
                <FormField
                  label="Company name"
                  name="company_name"
                  value={companyName}
                  onChange={(e) => setCompanyName(e.target.value)}
                  error={formErrors.company_name}
                  disabled={submitting}
                />
                <FormField
                  label="Posting URL"
                  type="url"
                  name="posting_url"
                  placeholder="https://..."
                  value={postingUrl}
                  onChange={(e) => setPostingUrl(e.target.value)}
                  error={formErrors.posting_url}
                  disabled={submitting}
                />
                <FormField
                  label="Linked analysis ID (optional)"
                  name="analysis_id"
                  value={analysisId}
                  onChange={(e) => setAnalysisId(e.target.value)}
                  error={formErrors.analysis_id}
                  disabled={submitting}
                />
                <div>
                  <label htmlFor="report-reason" className="block text-sm font-medium text-slate-700">
                    Reason *
                  </label>
                  <select
                    id="report-reason"
                    value={reason}
                    onChange={(e) => setReason(e.target.value)}
                    disabled={submitting}
                    className="mt-1.5 block w-full rounded-xl border border-slate-300 bg-white px-3.5 py-2.5 text-sm text-slate-900 focus:border-brand-600 focus:outline-none focus:ring-2 focus:ring-brand-100"
                  >
                    {REASONS.map((r) => (
                      <option key={r.value} value={r.value}>
                        {r.label}
                      </option>
                    ))}
                  </select>
                </div>
              </div>

              <div>
                <label htmlFor="report-desc" className="block text-sm font-medium text-slate-700">
                  What happened? *
                </label>
                <textarea
                  id="report-desc"
                  rows={4}
                  value={description}
                  onChange={(e) => setDescription(e.target.value)}
                  disabled={submitting}
                  placeholder="Describe why this posting is suspicious (10–2,000 characters)…"
                  className="mt-1.5 block w-full rounded-xl border border-slate-300 bg-white px-3.5 py-2.5 text-sm text-slate-900 placeholder:text-slate-400 focus:border-brand-600 focus:outline-none focus:ring-2 focus:ring-brand-100"
                />
                {formErrors.description && (
                  <p className="mt-1 text-sm text-rose-600">{formErrors.description}</p>
                )}
              </div>

              <div className="flex justify-end">
                <div className="sm:w-48">
                  <SubmitButton loading={submitting} loadingLabel="Submitting…">
                    <Flag className="h-4 w-4" aria-hidden="true" />
                    Submit report
                  </SubmitButton>
                </div>
              </div>
            </form>
          </CardContent>
        </Card>
      )}

      {/* Filter & My Reports */}
      <Card>
        <CardHeader className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <CardTitle>Your reports</CardTitle>
            <CardDescription>Track review outcomes for postings you reported.</CardDescription>
          </div>
          <select
            aria-label="Filter reports by status"
            value={statusFilter}
            onChange={(e) => {
              setStatusFilter(e.target.value)
              setPage(1)
            }}
            className="rounded-xl border border-slate-300 bg-white px-3 py-2 text-sm text-slate-800 focus:border-brand-600 focus:outline-none focus:ring-2 focus:ring-brand-100"
          >
            <option value="">All statuses</option>
            <option value="pending">Pending</option>
            <option value="under_review">Under review</option>
            <option value="verified">Verified</option>
            <option value="rejected">Rejected</option>
          </select>
        </CardHeader>

        {loading && (
          <CardContent className="space-y-3">
            {[0, 1, 2].map((k) => (
              <Skeleton key={k} className="h-16 w-full" />
            ))}
          </CardContent>
        )}

        {!loading && loadError && (
          <CardContent className="space-y-3">
            <Alert variant="error">{loadError}</Alert>
            <button
              type="button"
              onClick={() => setReloadKey((k) => k + 1)}
              className="rounded-xl border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
            >
              Try again
            </button>
          </CardContent>
        )}

        {!loading && !loadError && data && (
          <>
            {data.items.length === 0 ? (
              <EmptyState
                icon={ShieldAlert}
                title="No reports submitted"
                description="When you report a suspicious job or internship posting, its review status will appear here."
              />
            ) : (
              <div className="divide-y divide-slate-100">
                {data.items.map((item) => (
                  <div key={item.id} className="space-y-2 px-5 py-4 sm:px-6">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <p className="text-sm font-semibold text-slate-900">
                        {item.company_name || item.posting_url || 'Reported posting'}
                      </p>
                      <div className="flex items-center gap-2">
                        <Badge variant="neutral">
                          {REASONS.find((r) => r.value === item.reason)?.label ?? item.reason}
                        </Badge>
                        <Badge
                          variant={STATUS_VARIANTS[item.status] ?? 'neutral'}
                          dot
                          className="capitalize"
                        >
                          {item.status.replace('_', ' ')}
                        </Badge>
                      </div>
                    </div>
                    <p className="text-sm text-slate-600">{item.description}</p>
                    {item.admin_notes && (
                      <p className="rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-xs text-slate-600">
                        <span className="font-semibold text-slate-800">Admin note:</span>{' '}
                        {item.admin_notes}
                      </p>
                    )}
                    <p className="text-xs text-slate-400">
                      Submitted {formatDate(item.created_at)}
                    </p>
                  </div>
                ))}
              </div>
            )}

            {data.total_pages > 1 && (
              <div className="flex items-center justify-between border-t border-slate-100 px-5 py-3.5 sm:px-6">
                <p className="text-xs text-slate-500">
                  Page {data.page} of {data.total_pages}
                </p>
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    disabled={data.page <= 1}
                    onClick={() => setPage((p) => Math.max(1, p - 1))}
                    className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50"
                  >
                    <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
                    Previous
                  </button>
                  <button
                    type="button"
                    disabled={data.page >= data.total_pages}
                    onClick={() => setPage((p) => p + 1)}
                    className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50"
                  >
                    Next
                    <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
                  </button>
                </div>
              </div>
            )}
          </>
        )}
      </Card>
    </div>
  )
}
