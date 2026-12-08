import Alert from '../Alert'
import Spinner from '../Spinner'
import Modal from './Modal'

export default function ConfirmDialog({
  open,
  onClose,
  onConfirm,
  title,
  description,
  children,
  confirmLabel = 'Confirm',
  cancelLabel = 'Cancel',
  busyLabel,
  variant = 'primary',
  busy = false,
  confirmDisabled = false,
  error = null,
  maxWidth = 'max-w-md',
}) {
  const handleClose = () => {
    if (!busy) onClose?.()
  }

  const confirmClasses =
    variant === 'danger'
      ? 'bg-rose-600 text-white hover:bg-rose-700 focus-visible:ring-rose-500'
      : 'bg-brand-600 text-white hover:bg-brand-700 focus-visible:ring-brand-500'

  return (
    <Modal
      open={open}
      onClose={handleClose}
      title={title}
      description={description}
      maxWidth={maxWidth}
      footer={
        <>
          <button
            type="button"
            onClick={handleClose}
            disabled={busy}
            className="rounded-xl border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-700 transition hover:bg-slate-50 focus:outline-none focus-visible:ring-2 focus-visible:ring-brand-500 disabled:cursor-not-allowed disabled:opacity-60"
          >
            {cancelLabel}
          </button>
          <button
            type="button"
            onClick={onConfirm}
            disabled={busy || confirmDisabled}
            className={`inline-flex items-center justify-center gap-2 rounded-xl px-4 py-2 text-sm font-semibold transition focus:outline-none focus-visible:ring-2 focus-visible:ring-offset-2 disabled:cursor-not-allowed disabled:opacity-60 ${confirmClasses}`}
          >
            {busy && <Spinner className="h-4 w-4" />}
            {busy ? busyLabel || `${confirmLabel}…` : confirmLabel}
          </button>
        </>
      }
    >
      {(error || children) && (
        <div className="space-y-3">
          {error && <Alert variant="error">{error}</Alert>}
          {children}
        </div>
      )}
    </Modal>
  )
}
