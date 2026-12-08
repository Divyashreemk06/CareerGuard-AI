import { useEffect, useState } from 'react'
import {
  ArrowLeft,
  ArrowRight,
  Calendar,
  ExternalLink,
  Filter,
  History,
  ScanSearch,
  Search,
  X,
} from 'lucide-react'
import { Link } from 'react-router-dom'
import Alert from '../components/Alert'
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
import { listAnalyses } from '../services/analyses'
import { getApiErrorMessage } from '../utils/apiErrors'
import { formatDate, formatRiskScorePercent, getMlRiskScore } from '../utils/format'

const POSTING_TYPE_LABELS = { job: 'Job', internship: 'Internship' }

export default function AnalysisHistoryPage() {
  const [searchInput, setSearchInput] = useState('')
  const [search, setSearch] = useState('')
  const [riskLevel, setRiskLevel] = useState('')
  const [postingType, setPostingType] = useState('')
  const [fromDate, setFromDate] = useState('')
  const [toDate, setToDate] = useState('')
  const [page, setPage] = useState(1)

  const [data, setData] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)
  const [reloadKey, setReloadKey] = useState(0)

  const dateRangeInvalid = Boolean(fromDate && toDate && toDate < fromDate)

  useEffect(() => {
    if (dateRangeInvalid) {
      setLoading(false)
      setError('End date ("To") must be on or after the start date ("From").')
      return undefined
    }

    let cancelled = false
    setLoading(true)
    setError(null)

    listAnalyses({
      page,
      page_size: 10,
      risk_level: riskLevel || undefined,
      posting_type: postingType || undefined,
      from_date: fromDate || undefined,
      to_date: toDate || undefined,
      search: search || undefined,
    })
      .then((res) => {
        if (!cancelled) setData(res)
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
  }, [page, riskLevel, postingType, fromDate, toDate, search, reloadKey, dateRangeInvalid])

  function handleSearchSubmit(event) {
    event.preventDefault()
    setPage(1)
    setSearch(searchInput.trim().slice(0, 100))
  }

  function handleClearFilters() {
    setSearchInput('')
    setSearch('')
    setRiskLevel('')
    setPostingType('')
    setFromDate('')
    setToDate('')
    setPage(1)
  }

  const hasFilters = Boolean(search || riskLevel || postingType || fromDate || toDate)

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-slate-900">Analysis History</h1>
          <p className="mt-1 text-sm text-slate-500">
            Search, filter, and open detailed verification reports for your submitted postings.
          </p>
        </div>
        <Link
          to="/analyze"
          className="inline-flex items-center gap-2 self-start rounded-xl bg-brand-600 px-4 py-2.5 text-sm font-semibold text-white shadow-xs transition hover:bg-brand-700"
        >
          <ScanSearch className="h-4 w-4" aria-hidden="true" />
          New Analysis
        </Link>
      </div>

      {/* Search & Filter Controls */}
      <Card>
        <CardContent className="space-y-4 p-5">
          <form onSubmit={handleSearchSubmit} className="flex flex-col gap-3 sm:flex-row">
            <div className="relative flex-1">
              <Search
                className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400"
                aria-hidden="true"
              />
              <input
                type="search"
                maxLength={100}
                value={searchInput}
                onChange={(e) => setSearchInput(e.target.value)}
                placeholder="Search by job title or company name…"
                aria-label="Search analyses"
                className="block w-full rounded-xl border border-slate-300 bg-white py-2.5 pl-10 pr-4 text-sm text-slate-900 placeholder:text-slate-400 focus:border-brand-600 focus:outline-none focus:ring-2 focus:ring-brand-100"
              />
            </div>
            <button
              type="submit"
              className="rounded-xl bg-navy-900 px-5 py-2.5 text-sm font-semibold text-white transition hover:bg-navy-800"
            >
              Search
            </button>
          </form>

          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <div>
              <label
                htmlFor="filter-risk"
                className="flex items-center gap-1.5 text-xs font-medium text-slate-500"
              >
                <Filter className="h-3.5 w-3.5" aria-hidden="true" />
                Risk level
              </label>
              <select
                id="filter-risk"
                value={riskLevel}
                onChange={(e) => {
                  setRiskLevel(e.target.value)
                  setPage(1)
                }}
                className="mt-1 block w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-sm text-slate-800 focus:border-brand-600 focus:outline-none focus:ring-2 focus:ring-brand-100"
              >
                <option value="">All risk levels</option>
                <option value="low">Low risk</option>
                <option value="medium">Medium risk</option>
                <option value="high">High risk</option>
              </select>
            </div>

            <div>
              <label htmlFor="filter-type" className="block text-xs font-medium text-slate-500">
                Posting type
              </label>
              <select
                id="filter-type"
                value={postingType}
                onChange={(e) => {
                  setPostingType(e.target.value)
                  setPage(1)
                }}
                className="mt-1 block w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-sm text-slate-800 focus:border-brand-600 focus:outline-none focus:ring-2 focus:ring-brand-100"
              >
                <option value="">All types</option>
                <option value="job">Job</option>
                <option value="internship">Internship</option>
              </select>
            </div>

            <div>
              <label
                htmlFor="filter-from"
                className="flex items-center gap-1.5 text-xs font-medium text-slate-500"
              >
                <Calendar className="h-3.5 w-3.5" aria-hidden="true" />
                From date
              </label>
              <input
                id="filter-from"
                type="date"
                value={fromDate}
                onChange={(e) => {
                  setFromDate(e.target.value)
                  setPage(1)
                }}
                className="mt-1 block w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-sm text-slate-800 focus:border-brand-600 focus:outline-none focus:ring-2 focus:ring-brand-100"
              />
            </div>

            <div>
              <label
                htmlFor="filter-to"
                className="flex items-center gap-1.5 text-xs font-medium text-slate-500"
              >
                <Calendar className="h-3.5 w-3.5" aria-hidden="true" />
                To date
              </label>
              <input
                id="filter-to"
                type="date"
                value={toDate}
                onChange={(e) => {
                  setToDate(e.target.value)
                  setPage(1)
                }}
                className="mt-1 block w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-sm text-slate-800 focus:border-brand-600 focus:outline-none focus:ring-2 focus:ring-brand-100"
              />
            </div>
          </div>

          {hasFilters && (
            <div className="flex justify-end">
              <button
                type="button"
                onClick={handleClearFilters}
                className="inline-flex items-center gap-1 text-xs font-medium text-slate-600 hover:text-slate-900"
              >
                <X className="h-3.5 w-3.5" aria-hidden="true" />
                Clear all filters
              </button>
            </div>
          )}
        </CardContent>
      </Card>

      {/* Results list */}
      {loading && (
        <Card>
          <CardContent className="space-y-3">
            {[0, 1, 2, 3].map((k) => (
              <Skeleton key={k} className="h-16 w-full" />
            ))}
          </CardContent>
        </Card>
      )}

      {!loading && error && (
        <div className="space-y-3">
          <Alert variant="error">{error}</Alert>
          {!dateRangeInvalid && (
            <button
              type="button"
              onClick={() => setReloadKey((k) => k + 1)}
              className="rounded-xl border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
            >
              Try again
            </button>
          )}
        </div>
      )}

      {!loading && !error && data && (
        <Card>
          <CardHeader className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <CardTitle>Submitted postings</CardTitle>
              <CardDescription>
                {data.total_items} {data.total_items === 1 ? 'analysis' : 'analyses'} found
              </CardDescription>
            </div>
          </CardHeader>

          {data.items.length === 0 ? (
            <EmptyState
              icon={History}
              title={hasFilters ? 'No matching analyses' : 'No analyses yet'}
              description={
                hasFilters
                  ? 'Try adjusting your search keywords, risk filter, or date range.'
                  : 'Run your first job or internship check to build your verification history.'
              }
              action={
                hasFilters ? (
                  <button
                    type="button"
                    onClick={handleClearFilters}
                    className="rounded-xl border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
                  >
                    Reset filters
                  </button>
                ) : (
                  <Link
                    to="/analyze"
                    className="inline-flex items-center gap-2 rounded-xl bg-brand-600 px-4 py-2.5 text-sm font-semibold text-white hover:bg-brand-700"
                  >
                    <ScanSearch className="h-4 w-4" aria-hidden="true" />
                    Analyse a job
                  </Link>
                )
              }
            />
          ) : (
            <>
              <div className="divide-y divide-slate-100">
                {data.items.map((item) => (
                  <div
                    key={item.id}
                    className="flex flex-col gap-3 px-5 py-4 transition hover:bg-slate-50/70 sm:flex-row sm:items-center sm:justify-between sm:px-6"
                  >
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <Link
                          to={`/analyses/${item.id}`}
                          className="truncate text-sm font-semibold text-slate-900 hover:text-brand-600"
                        >
                          {item.job_title}
                        </Link>
                        <Badge variant="neutral" className="capitalize">
                          {POSTING_TYPE_LABELS[item.posting_type] ?? item.posting_type}
                        </Badge>
                      </div>
                      <p className="mt-1 text-xs text-slate-500">
                        {item.company_name || 'Company not provided'}
                        {formatDate(item.created_at) ? ` · ${formatDate(item.created_at)}` : ''}
                        {' · '}
                        {item.red_flag_count === 0
                          ? 'No flags'
                          : `${item.red_flag_count} ${item.red_flag_count === 1 ? 'flag' : 'flags'}`}
                        {item.has_feedback ? ' · Feedback given' : ''}
                      </p>
                    </div>

                    <div className="flex shrink-0 flex-wrap items-center gap-3">
                      <span
                        className="font-mono text-xs text-slate-600"
                        title="Uncalibrated score derived from the SVM decision margin, not a statistical fraud probability."
                      >
                        {formatRiskScorePercent(getMlRiskScore(item))} risk score
                      </span>
                      <Badge variant={item.risk_level} dot className="capitalize">
                        {item.risk_level} risk
                      </Badge>
                      <Badge variant={item.ml_label === 'fake' ? 'high' : 'low'}>
                        {item.ml_label === 'fake' ? 'Fake' : 'Legitimate'}
                      </Badge>
                      <Link
                        to={`/analyses/${item.id}`}
                        className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-semibold text-brand-600 transition hover:bg-brand-50"
                      >
                        View report
                        <ExternalLink className="h-3 w-3" aria-hidden="true" />
                      </Link>
                    </div>
                  </div>
                ))}
              </div>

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
      )}
    </div>
  )
}
