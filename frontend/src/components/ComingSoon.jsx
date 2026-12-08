import { Construction } from 'lucide-react'
import { Link } from 'react-router-dom'
import { Card, EmptyState } from './ui'

export default function ComingSoon({ title }) {
  return (
    <Card>
      <EmptyState
        icon={Construction}
        title={title}
        description="This workspace section is scheduled for a later phase."
        action={
          <Link
            to="/dashboard"
            className="inline-flex items-center rounded-xl bg-brand-600 px-4 py-2 text-sm font-semibold text-white transition hover:bg-brand-700"
          >
            Back to dashboard
          </Link>
        }
      />
    </Card>
  )
}
