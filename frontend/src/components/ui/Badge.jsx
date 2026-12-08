const VARIANTS = {
  neutral: 'bg-slate-100 text-slate-700 ring-slate-600/15 dark:bg-slate-800 dark:text-slate-200 dark:ring-slate-600/40',
  brand: 'bg-brand-50 text-brand-700 ring-brand-600/20 dark:bg-blue-950/70 dark:text-blue-200 dark:ring-blue-500/30',
  teal: 'bg-teal-50 text-teal-700 ring-teal-600/20 dark:bg-teal-950/70 dark:text-teal-200 dark:ring-teal-500/30',
  low: 'bg-emerald-50 text-emerald-700 ring-emerald-600/20 dark:bg-emerald-950/70 dark:text-emerald-200 dark:ring-emerald-500/30',
  medium: 'bg-amber-50 text-amber-700 ring-amber-600/20 dark:bg-amber-950/70 dark:text-amber-200 dark:ring-amber-500/30',
  high: 'bg-rose-50 text-rose-700 ring-rose-600/20 dark:bg-rose-950/70 dark:text-rose-200 dark:ring-rose-500/30',
}

const DOT_COLORS = {
  neutral: 'bg-slate-500',
  brand: 'bg-brand-600',
  teal: 'bg-teal-600',
  low: 'bg-emerald-500',
  medium: 'bg-amber-500',
  high: 'bg-rose-500',
}

export default function Badge({
  variant = 'neutral',
  dot = false,
  className = '',
  children,
}) {
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-xs font-semibold ring-1 ring-inset ${
        VARIANTS[variant] ?? VARIANTS.neutral
      } ${className}`}
    >
      {dot && (
        <span
          className={`h-1.5 w-1.5 rounded-full ${DOT_COLORS[variant] ?? DOT_COLORS.neutral}`}
          aria-hidden="true"
        />
      )}
      {children}
    </span>
  )
}
