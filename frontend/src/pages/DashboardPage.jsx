import { useEffect, useState } from 'react'
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  Circle,
  Compass,
  FileWarning,
  Pencil,
  ScanSearch,
  ShieldAlert,
  ShieldCheck,
  UserCheck,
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
  SkeletonCard,
} from '../components/ui'
import { useOptionalUserData } from '../context/UserDataContext'
import { getDashboardSummary } from '../services/dashboard'
import { getProfile } from '../services/profile'
import { getApiErrorMessage } from '../utils/apiErrors'
import { formatDate, formatRiskScorePercent, getMlRiskScore } from '../utils/format'
import { computeProfileCompletion } from '../utils/validation'

const POSTING_TYPE_LABELS = { job: 'Job', internship: 'Internship' }

function DashboardSkeleton() {
  return (
    <div role="status" aria-busy="true" className="space-y-6">
      <span className="sr-only">Loading your dashboard…</span>
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {[0, 1, 2, 3].map((key) => (
          <SkeletonCard key={key} lines={3} />
        ))}
      </div>
      <div className="grid gap-6 lg:grid-cols-12">
        <Card className="lg:col-span-7">
          <CardContent className="space-y-4">
            <Skeleton className="h-5 w-40" />
            {[0, 1, 2].map((key) => (
              <Skeleton key={key} className="h-14 w-full" />
            ))}
          </CardContent>
        </Card>
        <Card className="lg:col-span-5">
          <CardContent className="space-y-4">
            <Skeleton className="h-5 w-44" />
            {[0, 1, 2, 3].map((key) => (
              <Skeleton key={key} className="h-10 w-full" />
            ))}
          </CardContent>
        </Card>
      </div>
    </div>
  )
}

function StatCard({ label, value, subtitle, icon: Icon, iconTone, footer }) {
  return (
    <Card>
      <CardContent className="flex h-full flex-col justify-between p-5">
        <div className="flex items-start justify-between gap-3">
          <div>
            <p className="text-xs font-semibold uppercase tracking-wide text-slate-400">{label}</p>
            <p className="mt-2 text-3xl font-semibold tracking-tight text-slate-900">{value}</p>
          </div>
          <div className={`flex h-10 w-10 shrink-0 items-center justify-center rounded-xl ${iconTone}`}>
            <Icon className="h-5 w-5" aria-hidden="true" />
          </div>
        </div>
        <div className="mt-3">
          {subtitle && <p className="text-xs text-slate-500">{subtitle}</p>}
          {footer}
        </div>
      </CardContent>
    </Card>
  )
}

function RecentAnalysesCard({ items }) {
  return (
    <Card aria-labelledby="recent-heading" className="lg:col-span-7">
      <CardHeader className="flex items-center justify-between gap-4">
        <div>
          <CardTitle id="recent-heading">Recent analysis activity</CardTitle>
          <CardDescription>Your latest job and internship verifications.</CardDescription>
        </div>
        {items.length > 0 && (
          <Link
            to="/analyses"
            className="inline-flex items-center gap-1 text-sm font-medium text-brand-600 hover:text-brand-700"
          >
            View all
            <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
          </Link>
        )}
      </CardHeader>

      {items.length === 0 ? (
        <EmptyState
          icon={ScanSearch}
          title="No analyses yet"
          description="Submit your first job or internship posting to get ML risk scoring, red-flag checks, and clear next steps."
          action={
            <Link
              to="/analyze"
              className="inline-flex items-center gap-2 rounded-xl bg-brand-600 px-4 py-2.5 text-sm font-semibold text-white shadow-xs transition hover:bg-brand-700 focus:outline-none focus-visible:ring-2 focus-visible:ring-brand-500 focus-visible:ring-offset-2"
            >
              <ScanSearch className="h-4 w-4" aria-hidden="true" />
              Analyse your first job
            </Link>
          }
        />
      ) : (
        <ul className="divide-y divide-slate-100">
          {items.map((item) => (
            <li key={item.id}>
              <Link
                to={`/analyses/${item.id}`}
                className="flex flex-col gap-2.5 px-5 py-4 transition hover:bg-slate-50/80 focus:outline-none focus-visible:bg-brand-50/60 sm:flex-row sm:items-center sm:justify-between sm:gap-4 sm:px-6"
              >
                <div className="min-w-0">
                  <p className="truncate text-sm font-semibold text-slate-900">{item.job_title}</p>
                  <p className="mt-0.5 truncate text-xs text-slate-500">
                    {item.company_name || 'Company not provided'}
                    {' · '}
                    {POSTING_TYPE_LABELS[item.posting_type] ?? item.posting_type}
                    {formatDate(item.created_at) && ` · ${formatDate(item.created_at)}`}
                  </p>
                </div>

                <div className="flex shrink-0 flex-wrap items-center gap-2.5">
                  <span
                    className="font-mono text-xs text-slate-500"
                    title="Uncalibrated score derived from the SVM decision margin, not a statistical fraud probability."
                  >
                    {formatRiskScorePercent(getMlRiskScore(item))} risk score
                  </span>
                  <span className="text-xs text-slate-400">·</span>
                  <span className="text-xs text-slate-500">
                    {item.red_flag_count === 0
                      ? 'No flags'
                      : `${item.red_flag_count} ${item.red_flag_count === 1 ? 'flag' : 'flags'}`}
                  </span>
                  <Badge variant={item.risk_level} dot className="capitalize">
                    {item.risk_level} risk
                  </Badge>
                </div>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </Card>
  )
}

function CareerProgressCard({ summary, profileCompletion }) {
  const total = summary.total_analyses
  const lowPct = total > 0 ? Math.round((summary.by_risk_level.low / total) * 100) : 0
  const medPct = total > 0 ? Math.round((summary.by_risk_level.medium / total) * 100) : 0
  const highPct = total > 0 ? Math.max(0, 100 - lowPct - medPct) : 0

  const steps = [
    {
      label: 'Complete your student profile',
      detail:
        profileCompletion && profileCompletion.percent === 100
          ? 'Personal, academic, and professional details are complete.'
          : 'Add your personal, academic, and career details.',
      done: profileCompletion?.percent === 100,
      to: '/profile',
      cta: 'Profile',
    },
    {
      label: 'Verify your first job or internship',
      detail:
        total > 0
          ? `${total} ${total === 1 ? 'posting' : 'postings'} checked so far.`
          : 'Paste a listing or job URL before applying.',
      done: total > 0,
      to: '/analyze',
      cta: 'Analyse',
    },
    {
      label: 'Review skill-gap & career roadmap',
      detail: 'Explore target tracks and safe employer verification habits.',
      done: false,
      to: '/career',
      cta: 'Explore',
    },
    {
      label: 'Report suspicious postings',
      detail:
        (summary.total_reports ?? 0) > 0
          ? `${summary.total_reports} ${summary.total_reports === 1 ? 'report' : 'reports'} submitted.`
          : 'Help flag fraudulent recruiters for admin review.',
      done: (summary.total_reports ?? 0) > 0,
      to: '/reports',
      cta: 'Reports',
    },
  ]

  return (
    <Card className="lg:col-span-5">
      <CardHeader>
        <CardTitle>Career progress &amp; next steps</CardTitle>
        <CardDescription>Real safety milestones and risk distribution.</CardDescription>
      </CardHeader>
      <CardContent className="space-y-5">
        {/* Risk breakdown bar (strictly from real counts) */}
        <div className="rounded-xl border border-slate-200/80 bg-slate-50/70 p-4">
          <div className="flex items-center justify-between text-xs font-medium text-slate-600">
            <span>Risk distribution</span>
            <span className="font-mono text-slate-500">{total} total</span>
          </div>
          {total > 0 ? (
            <>
              <div className="mt-2.5 flex h-2.5 overflow-hidden rounded-full bg-slate-200">
                {lowPct > 0 && (
                  <div
                    className="bg-emerald-500"
                    style={{ width: `${lowPct}%` }}
                    title={`Low risk: ${summary.by_risk_level.low}`}
                  />
                )}
                {medPct > 0 && (
                  <div
                    className="bg-amber-500"
                    style={{ width: `${medPct}%` }}
                    title={`Medium risk: ${summary.by_risk_level.medium}`}
                  />
                )}
                {highPct > 0 && (
                  <div
                    className="bg-rose-500"
                    style={{ width: `${highPct}%` }}
                    title={`High risk: ${summary.by_risk_level.high}`}
                  />
                )}
              </div>
              <div className="mt-2.5 flex flex-wrap gap-x-4 gap-y-1 text-xs text-slate-500">
                <span className="inline-flex items-center gap-1.5">
                  <span className="h-2 w-2 rounded-full bg-emerald-500" />
                  Low ({summary.by_risk_level.low})
                </span>
                <span className="inline-flex items-center gap-1.5">
                  <span className="h-2 w-2 rounded-full bg-amber-500" />
                  Medium ({summary.by_risk_level.medium})
                </span>
                <span className="inline-flex items-center gap-1.5">
                  <span className="h-2 w-2 rounded-full bg-rose-500" />
                  High ({summary.by_risk_level.high})
                </span>
              </div>
            </>
          ) : (
            <p className="mt-2 text-xs text-slate-500">
              Risk breakdown appears once you run your first posting check.
            </p>
          )}
        </div>

        {/* Recommended next steps */}
        <ul className="space-y-2.5">
          {steps.map((step) => (
            <li
              key={step.label}
              className="flex items-start justify-between gap-3 rounded-xl border border-slate-200/70 p-3 transition hover:border-slate-300"
            >
              <div className="flex items-start gap-2.5">
                {step.done ? (
                  <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-teal-600" aria-hidden="true" />
                ) : (
                  <Circle className="mt-0.5 h-4 w-4 shrink-0 text-slate-300" aria-hidden="true" />
                )}
                <div>
                  <p className="text-sm font-medium text-slate-900">{step.label}</p>
                  <p className="text-xs text-slate-500">{step.detail}</p>
                </div>
              </div>
              <Link
                to={step.to}
                className="shrink-0 rounded-lg border border-slate-200 px-2.5 py-1 text-xs font-medium text-brand-600 transition hover:bg-brand-50"
              >
                {step.cta}
              </Link>
            </li>
          ))}
        </ul>
      </CardContent>
    </Card>
  )
}

export default function DashboardPage() {
  const userData = useOptionalUserData()

  const [summary, setSummary] = useState(null)
  const [localProfile, setLocalProfile] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)
  const [reloadKey, setReloadKey] = useState(0)

  const profile = userData ? userData.profile : localProfile

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setError(null)

    getDashboardSummary()
      .then((data) => {
        if (!cancelled) setSummary(data)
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
  }, [reloadKey])

  useEffect(() => {
    if (userData) {
      if (reloadKey > 0) userData.refreshProfile()
      return undefined
    }
    let cancelled = false
    getProfile()
      .then((data) => {
        if (!cancelled) setLocalProfile(data)
      })
      .catch(() => {
        // Non-critical: welcome message falls back to "Welcome back!" and profile completion shows '—'.
      })
    return () => {
      cancelled = true
    }
  }, [userData, reloadKey])

  const fullName = profile?.full_name?.trim() || null
  const collegeName = (profile?.college || profile?.college_name || '').trim() || null
  const profileCompletion = computeProfileCompletion(profile)
  const suspiciousCount = summary
    ? summary.by_risk_level.high + summary.by_risk_level.medium
    : 0

  return (
    <div className="space-y-6">
      {/* Personalized welcome banner */}
      <section
        aria-labelledby="welcome-heading"
        className="flex flex-col gap-5 rounded-2xl border border-navy-800/80 bg-navy-900 p-6 text-white shadow-[var(--shadow-card)] sm:flex-row sm:items-center sm:justify-between"
      >
        <div className="min-w-0">
          <span className="inline-flex items-center gap-1.5 rounded-full border border-teal-600/30 bg-teal-600/15 px-2.5 py-0.5 text-xs font-medium text-teal-100">
            <ShieldCheck className="h-3.5 w-3.5 text-teal-400" aria-hidden="true" />
            CareerGuard Verification Workspace
          </span>
          <h1 id="welcome-heading" className="mt-2.5 truncate text-2xl font-semibold tracking-tight">
            {fullName ? `Welcome back, ${fullName}!` : 'Welcome back!'}
          </h1>
          <p className="mt-1 truncate text-sm text-slate-300">
            {collegeName
              ? `${collegeName} · Screen job and internship listings before sharing personal information.`
              : 'Screen job and internship listings before sharing personal information.'}
          </p>
        </div>

        <div className="flex shrink-0 flex-wrap items-center gap-3">
          <Link
            to="/profile"
            className="inline-flex items-center gap-2 rounded-xl border border-white/15 bg-white/5 px-4 py-2.5 text-sm font-medium text-white transition hover:bg-white/10 focus:outline-none focus-visible:ring-2 focus-visible:ring-white"
          >
            <Pencil className="h-4 w-4 text-teal-300" aria-hidden="true" />
            Edit Profile
          </Link>
          <Link
            to="/career"
            className="inline-flex items-center gap-2 rounded-xl border border-white/15 bg-white/5 px-4 py-2.5 text-sm font-medium text-white transition hover:bg-white/10 focus:outline-none focus-visible:ring-2 focus-visible:ring-white"
          >
            <Compass className="h-4 w-4 text-teal-300" aria-hidden="true" />
            Career Guide
          </Link>
          <Link
            to="/analyze"
            className="inline-flex items-center gap-2 rounded-xl bg-brand-600 px-4 py-2.5 text-sm font-semibold text-white shadow-xs transition hover:bg-brand-500 focus:outline-none focus-visible:ring-2 focus-visible:ring-white"
          >
            <ScanSearch className="h-4 w-4" aria-hidden="true" />
            Analyse a job
          </Link>
        </div>
      </section>

      {loading && <DashboardSkeleton />}

      {!loading && error && (
        <div className="space-y-3">
          <Alert variant="error">{error}</Alert>
          <button
            type="button"
            onClick={() => setReloadKey((key) => key + 1)}
            className="rounded-xl border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-700 transition hover:bg-slate-50 focus:outline-none focus-visible:ring-2 focus-visible:ring-brand-500 focus-visible:ring-offset-2"
          >
            Try again
          </button>
        </div>
      )}

      {!loading && !error && summary && (
        <>
          <section aria-label="Analysis summary" className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <StatCard
              label="Jobs analysed"
              value={summary.total_analyses}
              subtitle={`${summary.by_posting_type?.job ?? 0} jobs · ${summary.by_posting_type?.internship ?? 0} internships`}
              icon={ScanSearch}
              iconTone="bg-brand-50 text-brand-600 ring-1 ring-brand-600/15"
            />
            <StatCard
              label="Suspicious detected"
              value={suspiciousCount}
              subtitle={`${summary.by_risk_level.high} high risk · ${summary.by_risk_level.medium} medium risk`}
              icon={ShieldAlert}
              iconTone="bg-rose-50 text-rose-600 ring-1 ring-rose-600/15"
            />
            <StatCard
              label="Low-risk verified"
              value={summary.by_risk_level.low}
              subtitle={`${summary.total_reports ?? 0} community ${(summary.total_reports ?? 0) === 1 ? 'report' : 'reports'} filed`}
              icon={FileWarning}
              iconTone="bg-emerald-50 text-emerald-600 ring-1 ring-emerald-600/15"
            />
            <StatCard
              label="Profile completion"
              value={profileCompletion ? `${profileCompletion.percent}%` : '—'}
              subtitle={
                profileCompletion
                  ? `${profileCompletion.done} of ${profileCompletion.total} fields completed`
                  : 'Profile details unavailable'
              }
              icon={UserCheck}
              iconTone="bg-teal-50 text-teal-600 ring-1 ring-teal-600/15"
              footer={
                profileCompletion && (
                  <div className="mt-2.5 space-y-1.5">
                    <div className="h-1.5 overflow-hidden rounded-full bg-slate-100">
                      <div
                        className="h-full rounded-full bg-teal-600 transition-all"
                        style={{ width: `${profileCompletion.percent}%` }}
                      />
                    </div>
                    <Link
                      to="/profile"
                      className="inline-block text-xs font-medium text-brand-600 hover:text-brand-700"
                    >
                      {profileCompletion.percent < 100 ? 'Complete profile →' : 'Edit profile →'}
                    </Link>
                  </div>
                )
              }
            />
          </section>

          <div className="grid gap-6 lg:grid-cols-12">
            <RecentAnalysesCard items={summary.recent_analyses} />
            <CareerProgressCard summary={summary} profileCompletion={profileCompletion} />
          </div>

          <div className="flex items-start gap-2.5 rounded-xl border border-slate-200/80 bg-white px-4 py-3 text-xs leading-relaxed text-slate-500">
            <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-500" aria-hidden="true" />
            <p>
              CareerGuard AI is a decision-support tool. It cannot guarantee that a posting is
              genuine or fake, so always verify an employer independently before sharing personal
              details or paying any fee.
            </p>
          </div>
        </>
      )}
    </div>
  )
}
