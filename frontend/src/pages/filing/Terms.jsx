import { StatusMark } from '../../components/StatusMark'
import { display } from './value'

const looks = {
  VERIFIED: { ok: true, label: 'Verified', color: 'text-good' },
  NEEDS_CHECK: { ok: 'check', label: 'Needs check', color: 'text-check' },
  NOT_FOUND: { ok: null, label: 'Not found', color: 'text-muted' },
}

export function Terms({ groups, selected, onSelect }) {
  const terms = groups.flatMap((group) => group.terms)
  const count = (status) => terms.filter((term) => term.status === status).length
  return (
    <>
      {count('NOT_FOUND') === terms.length ? (
        <p>
          None of the terms were found. CAACE only reads letters of offer for tender-offer buybacks
          so far.
        </p>
      ) : (
        <p>
          {Object.entries(looks)
            .filter(([status]) => count(status))
            .map(([status, look]) => `${count(status)} ${look.label.toLowerCase()}`)
            .join(', ')}
          . Choose a term to see it in the filing.
        </p>
      )}
      {groups.map((group) => (
        <section key={group.title} aria-label={group.title}>
          <h2 className="mt-6 mb-2 text-lg font-bold">{group.title}</h2>
          <ul className="divide-y divide-line overflow-hidden rounded-lg border border-line">
            {group.terms.map((term) => (
              <li key={term.name}>
                <Term term={term} isSelected={term === selected} onSelect={onSelect} />
              </li>
            ))}
          </ul>
        </section>
      ))}
    </>
  )
}

function Term({ term, isSelected, onSelect }) {
  const look = looks[term.status]
  const value = display(term)
  const content = (
    <>
      <span className="flex flex-wrap items-baseline justify-between gap-x-4">
        <span className="text-muted">{term.label}</span>
        {value && <span className="min-w-0 text-right font-semibold wrap-anywhere">{value}</span>}
      </span>
      <span className="mt-1 flex flex-wrap justify-between gap-x-4 text-sm">
        <span className={`flex gap-1.5 ${look.color}`}>
          <span aria-hidden="true">
            <StatusMark ok={look.ok} />
          </span>
          <span className="mt-0.5">{look.label}</span>
        </span>
        {term.page && <span className="mt-0.5 text-muted">Page {term.page}</span>}
      </span>
      {term.note && <span className="mt-1 block text-sm">{term.note}</span>}
      {term.quote && (isSelected || !term.page) && (
        <span className="mt-2 block border-l-2 border-line pl-3 text-sm wrap-anywhere text-muted">
          {term.page ? '' : 'The AI wrote: '}“{term.quote}”
        </span>
      )}
    </>
  )
  // Without a page there is nothing to open.
  if (!term.page) return <div className="px-4 py-3">{content}</div>
  return (
    <button
      type="button"
      aria-pressed={isSelected}
      onClick={() => onSelect(term)}
      className="block w-full cursor-pointer px-4 py-3 text-left -outline-offset-2 hover:bg-panel aria-pressed:bg-panel aria-pressed:shadow-[inset_4px_0_0_var(--color-ink)]"
    >
      {content}
    </button>
  )
}
