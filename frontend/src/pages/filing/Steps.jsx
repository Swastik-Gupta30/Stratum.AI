import { StatusMark } from '../../components/StatusMark'
import { readingSteps, statusNames } from '../../filingStatus'

export function Steps({ status }) {
  if (status === 'FINALISING') {
    return (
      <p role="status" className="mb-6 rounded-lg border border-line bg-panel p-5">
        Approved. CAACE is writing the report…
      </p>
    )
  }
  const current = readingSteps.indexOf(status)
  return (
    <div className="rounded-lg border border-line bg-panel p-5">
      <h2 className="text-lg font-bold">Reading this filing</h2>
      <p className="mt-1 text-muted">
        This usually takes a few minutes. You can leave this page and come back.
      </p>
      <ol className="mt-4 space-y-3">
        {readingSteps.map((step, index) => (
          <li
            key={step}
            aria-current={index === current ? 'step' : undefined}
            className={`flex gap-2.5 ${index === current ? 'font-semibold' : 'text-muted'}`}
          >
            {index < current ? (
              <StatusMark ok label="Done" />
            ) : (
              <span
                aria-hidden="true"
                className={`mt-0.5 size-5 flex-none rounded-full border-2 ${index === current ? 'border-line border-t-ink motion-safe:animate-spin' : 'border-line'}`}
              />
            )}
            {statusNames[step]}
          </li>
        ))}
      </ol>
      <p role="status" className="sr-only">
        {statusNames[status]}
      </p>
    </div>
  )
}
