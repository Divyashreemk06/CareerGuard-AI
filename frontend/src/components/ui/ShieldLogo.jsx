const SIZES = {
  sm: 'h-7 w-7',
  md: 'h-8 w-8',
  lg: 'h-10 w-10',
}

export default function ShieldLogo({
  size = 'md',
  showWordmark = true,
  wordmarkClassName = 'text-slate-900',
  subtitle,
}) {
  return (
    <span className="inline-flex items-center gap-2.5">
      <span className="relative flex shrink-0 items-center justify-center rounded-xl bg-brand-600/10 p-1 ring-1 ring-brand-600/20">
        <svg viewBox="0 0 32 32" className={SIZES[size] ?? SIZES.md} aria-hidden="true">
          <defs>
            <linearGradient id="cg-shield-grad" x1="4" y1="2" x2="28" y2="30" gradientUnits="userSpaceOnUse">
              <stop offset="0%" stopColor="#2563eb" />
              <stop offset="100%" stopColor="#0f172a" />
            </linearGradient>
          </defs>
          <path
            d="M16 2 4 7v8c0 7.5 5 13.2 12 15 7-1.8 12-7.5 12-15V7L16 2Z"
            fill="url(#cg-shield-grad)"
          />
          <path
            d="m11 16 3.8 3.8L22 12.2"
            fill="none"
            stroke="#5eead4"
            strokeWidth="2.8"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        </svg>
      </span>
      {showWordmark && (
        <span className="flex flex-col leading-none">
          <span className={`text-base font-bold tracking-tight ${wordmarkClassName}`}>
            CareerGuard <span className="text-brand-600">AI</span>
          </span>
          {subtitle && (
            <span className="mt-0.5 text-[11px] font-medium text-slate-500">{subtitle}</span>
          )}
        </span>
      )}
    </span>
  )
}
