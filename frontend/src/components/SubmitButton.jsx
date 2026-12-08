import Spinner from './Spinner'

export default function SubmitButton({ loading = false, loadingLabel = 'Please wait…', children, ...rest }) {
  return (
    <button
      type="submit"
      disabled={loading}
      className="flex w-full items-center justify-center gap-2 rounded-xl bg-brand-600 px-4 py-2.5 text-sm font-semibold text-white shadow-xs transition hover:bg-brand-700 focus:outline-none focus-visible:ring-2 focus-visible:ring-brand-500 focus-visible:ring-offset-2 disabled:cursor-not-allowed disabled:opacity-60"
      {...rest}
    >
      {loading && <Spinner className="h-4 w-4" />}
      {loading ? loadingLabel : children}
    </button>
  )
}
