/** A tick or a cross. Differs in shape as well as colour. */
export function StatusMark({ ok }) {
  return (
    <svg
      viewBox="0 0 20 20"
      role="img"
      aria-label={ok ? 'Working' : 'Problem'}
      className={`mt-0.5 size-5 flex-none ${ok ? 'text-good' : 'text-bad'}`}
    >
      <circle cx="10" cy="10" r="9" fill="currentColor" />
      <path
        d={ok ? 'M6 10.5l2.7 2.7L14 7.5' : 'M7 7l6 6M13 7l-6 6'}
        fill="none"
        stroke="var(--color-page)"
        strokeWidth="2"
        strokeLinecap="round"
      />
    </svg>
  )
}
