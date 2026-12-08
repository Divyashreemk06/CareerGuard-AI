export function Card({ className = '', interactive = false, children, ...props }) {
  return (
    <div
      className={`rounded-2xl border border-slate-200/80 bg-white shadow-[var(--shadow-card)] ${
        interactive ? 'transition duration-150 hover:border-slate-300 hover:shadow-md' : ''
      } ${className}`}
      {...props}
    >
      {children}
    </div>
  )
}

export function CardHeader({ className = '', children }) {
  return (
    <div className={`border-b border-slate-100 px-5 py-4 sm:px-6 ${className}`}>{children}</div>
  )
}

export function CardTitle({ as: Tag = 'h2', className = '', children, ...props }) {
  return (
    <Tag className={`text-base font-semibold tracking-tight text-slate-900 ${className}`} {...props}>
      {children}
    </Tag>
  )
}

export function CardDescription({ className = '', children }) {
  return <p className={`mt-1 text-sm text-slate-500 ${className}`}>{children}</p>
}

export function CardContent({ className = '', children }) {
  return <div className={`p-5 sm:p-6 ${className}`}>{children}</div>
}

export default Card
