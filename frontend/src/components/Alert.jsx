import { AlertCircle, AlertTriangle, CheckCircle2, Info } from 'lucide-react'

const STYLES = {
  error:
    'border-rose-200 bg-rose-50/90 text-rose-900 dark:border-rose-800/70 dark:bg-rose-950/50 dark:text-rose-200',
  warning:
    'border-amber-200 bg-amber-50/90 text-amber-900 dark:border-amber-800/70 dark:bg-amber-950/50 dark:text-amber-200',
  success:
    'border-emerald-200 bg-emerald-50/90 text-emerald-900 dark:border-emerald-800/70 dark:bg-emerald-950/50 dark:text-emerald-200',
  info:
    'border-brand-200 bg-brand-50/90 text-brand-700 dark:border-blue-800/70 dark:bg-blue-950/50 dark:text-blue-200',
}

const ICONS = {
  error: AlertCircle,
  warning: AlertTriangle,
  success: CheckCircle2,
  info: Info,
}

export default function Alert({ variant = 'info', className = '', children }) {
  const Icon = ICONS[variant] ?? Info

  return (
    <div
      role={variant === 'error' ? 'alert' : 'status'}
      className={`flex items-start gap-2.5 rounded-xl border px-3.5 py-2.5 text-sm leading-relaxed ${
        STYLES[variant] ?? STYLES.info
      } ${className}`}
    >
      <Icon className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
      <div className="min-w-0 flex-1">{children}</div>
    </div>
  )
}
