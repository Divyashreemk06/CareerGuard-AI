export default function EmptyState({ icon: IconComponent, title, description, action, className = '' }) {
  return (
    <div className={`px-6 py-12 text-center ${className}`}>
      {IconComponent && (
        <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-brand-50 text-brand-600 ring-1 ring-brand-600/15">
          <IconComponent className="h-6 w-6" aria-hidden="true" />
        </div>
      )}
      <h3 className="mt-4 text-base font-semibold text-slate-900">{title}</h3>
      {description && (
        <p className="mx-auto mt-1.5 max-w-sm text-sm leading-relaxed text-slate-500">
          {description}
        </p>
      )}
      {action && <div className="mt-5 flex justify-center">{action}</div>}
    </div>
  )
}
