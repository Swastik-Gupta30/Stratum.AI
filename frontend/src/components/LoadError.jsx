export function LoadError({ error, onRetry }) {
  return (
    <div className="rounded-lg border border-line bg-panel p-6">
      <p className="font-semibold">This page couldn't load</p>
      <p className="mt-1 text-muted">{error.message}</p>
      <button
        type="button"
        onClick={onRetry}
        className="mt-4 min-h-11 cursor-pointer rounded-md bg-ink px-4 font-semibold text-page"
      >
        Try again
      </button>
    </div>
  )
}
