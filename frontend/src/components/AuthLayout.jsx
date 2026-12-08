import { FileSearch, Lock, ShieldCheck, Sparkles } from 'lucide-react'
import { Link } from 'react-router-dom'
import { useAuth } from '../hooks/useAuth'
import Alert from './Alert'
import ShieldLogo from './ui/ShieldLogo'

const HIGHLIGHTS = [
  {
    icon: ShieldCheck,
    title: 'ML Risk Classification',
    description: 'Scores postings using our trained Linear SVM + TF-IDF fraud classifier.',
  },
  {
    icon: FileSearch,
    title: 'Deterministic Red-Flag Checks',
    description: 'Surfaces fee requests, sensitive document asks, and suspicious contact channels.',
  },
  {
    icon: Sparkles,
    title: 'Clear AI Explanations',
    description: 'Plain-language summaries and actionable safety checks before you apply.',
  },
]

// Split-screen page shell for login, registration and password reset.
export default function AuthLayout({ title, subtitle, footer, children }) {
  const { configured } = useAuth()

  return (
    <div className="min-h-screen bg-canvas lg:grid lg:grid-cols-12">
      {/* Left brand & verification overview panel (desktop) */}
      <aside className="relative hidden flex-col justify-between overflow-hidden bg-navy-900 px-10 py-10 text-slate-100 lg:col-span-5 lg:flex xl:px-14">
        <div
          className="pointer-events-none absolute inset-0 opacity-20"
          style={{
            backgroundImage:
              'radial-gradient(circle at 20% 20%, rgba(37, 99, 235, 0.35), transparent 55%), radial-gradient(circle at 85% 80%, rgba(13, 148, 136, 0.25), transparent 50%)',
          }}
          aria-hidden="true"
        />

        <div className="relative z-10">
          <Link to="/" aria-label="CareerGuard AI home" className="inline-flex">
            <ShieldLogo wordmarkClassName="text-white" />
          </Link>

          <div className="mt-14 max-w-md">
            <span className="inline-flex items-center gap-1.5 rounded-full border border-teal-600/30 bg-teal-600/10 px-3 py-1 text-xs font-medium text-teal-100">
              <Lock className="h-3.5 w-3.5 text-teal-400" aria-hidden="true" />
              Student &amp; Graduate Protection
            </span>
            <h2 className="mt-5 text-2xl font-semibold tracking-tight text-white xl:text-3xl">
              Verify job and internship offers before you share personal details.
            </h2>
            <p className="mt-3 text-sm leading-relaxed text-slate-300">
              Screen suspicious listings in seconds with machine learning risk scoring, heuristic
              checks, and transparent reasoning.
            </p>
          </div>

          <ul className="mt-10 max-w-md space-y-5">
            {HIGHLIGHTS.map((item) => {
              const Icon = item.icon
              return (
                <li key={item.title} className="flex items-start gap-3.5">
                  <div className="mt-0.5 flex h-9 w-9 shrink-0 items-center justify-center rounded-xl border border-white/10 bg-white/5 text-teal-300">
                    <Icon className="h-4 w-4" aria-hidden="true" />
                  </div>
                  <div>
                    <p className="text-sm font-semibold text-white">{item.title}</p>
                    <p className="mt-0.5 text-xs leading-relaxed text-slate-400">
                      {item.description}
                    </p>
                  </div>
                </li>
              )
            })}
          </ul>
        </div>

        <p className="relative z-10 max-w-md border-t border-white/10 pt-6 text-xs leading-relaxed text-slate-400">
          CareerGuard AI is a decision-support tool. Always verify employer details independently
          before sharing documents or paying fees.
        </p>
      </aside>

      {/* Right authentication card */}
      <main className="flex min-h-screen items-center justify-center px-4 py-10 sm:px-6 lg:col-span-7 lg:px-12">
        <div className="w-full max-w-md">
          <div className="mb-7 flex justify-center lg:hidden">
            <Link to="/" aria-label="CareerGuard AI home">
              <ShieldLogo />
            </Link>
          </div>

          <div className="rounded-2xl border border-slate-200/90 bg-white p-6 shadow-[var(--shadow-card)] sm:p-8">
            <div>
              <h1 className="text-2xl font-semibold tracking-tight text-slate-900">{title}</h1>
              {subtitle && <p className="mt-1.5 text-sm text-slate-500">{subtitle}</p>}
            </div>

            {!configured && (
              <Alert variant="error" className="mt-4">
                Supabase is not configured. Copy <code>frontend/.env.example</code> to{' '}
                <code>frontend/.env.local</code>, set <code>VITE_SUPABASE_URL</code> and{' '}
                <code>VITE_SUPABASE_ANON_KEY</code>, then restart the dev server.
              </Alert>
            )}

            <div className="mt-6">{children}</div>
          </div>

          {footer && <p className="mt-6 text-center text-sm text-slate-600">{footer}</p>}
        </div>
      </main>
    </div>
  )
}
