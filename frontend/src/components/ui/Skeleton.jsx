export function Skeleton({ className = '' }) {
  return (
    <div
      className={`animate-pulse rounded-lg bg-slate-200/75 ${className}`}
      aria-hidden="true"
    />
  )
}

export function SkeletonCard({ lines = 2, className = '' }) {
  return (
    <div
      className={`rounded-2xl border border-slate-200/80 bg-white p-5 shadow-[var(--shadow-card)] ${className}`}
      aria-hidden="true"
    >
      <Skeleton className="h-4 w-24" />
      <Skeleton className="mt-3 h-7 w-16" />
      {lines > 2 && <Skeleton className="mt-3 h-3 w-32" />}
    </div>
  )
}

export default Skeleton
