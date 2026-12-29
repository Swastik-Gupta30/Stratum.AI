import { isWorking, statusNames } from '../filingStatus'

const looks = {
  true: { label: 'Working', color: 'text-good', path: 'M6 10.5l2.7 2.7L14 7.5' },
  false: { label: 'Problem', color: 'text-bad', path: 'M7 7l6 6M13 7l-6 6' },
  check: { label: 'Needs check', color: 'text-check', path: 'M10 5.5v5.5M10 14.2v.01' },
  corrected: { label: 'Corrected', color: 'text-changed', path: 'M6.5 13.5l.8-2.8 5-5 2 2-5 5z' },
  null: { label: 'Unknown', color: 'text-muted', path: 'M6 10h8' },
}

/**
 * `ok`: true is a tick, false a cross, "check" an exclamation mark,
 * "corrected" a pencil and null a dash. Differs in shape as well as colour. */
export function StatusMark({ ok, label }) {
  const look = looks[ok]
  return (
    <svg
      viewBox="0 0 20 20"
      role="img"
      aria-label={label ?? look.label}
      className={`mt-0.5 size-5 flex-none ${look.color}`}
    >
      <circle cx="10" cy="10" r="9" fill="currentColor" />
      <path
        d={look.path}
        fill="none"
        stroke="var(--color-page)"
        strokeWidth="2"
        strokeLinecap="round"
      />
    </svg>
  )
}

export function Spinner() {
  return (
    <span
      aria-hidden="true"
      className="inline-block size-4 flex-none rounded-full border-2 border-line border-t-changed motion-safe:animate-spin"
    />
  )
}

const marks = { IN_REVIEW: 'check', COMPLETED: true, REJECTED: null, FAILED: false }

/** The status of a filing in words, with its mark. */
export function FilingStatus({ filing }) {
  return (
    <span className="flex items-baseline gap-1.5">
      {isWorking(filing) ? (
        <span className="mt-1 flex self-start">
          <Spinner />
        </span>
      ) : (
        <span aria-hidden="true" className="self-start">
          <StatusMark ok={marks[filing.status]} />
        </span>
      )}
      <span>{statusNames[filing.status]}</span>
    </span>
  )
}
