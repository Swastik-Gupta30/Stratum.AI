import { useState } from 'react'
import { useMay } from '../../api'
import { StatusMark } from '../../components/StatusMark'
import { Change } from './Change'
import { CorrectTerm } from './CorrectTerm'
import { display } from './value'

const looks = {
  VERIFIED: { ok: true, label: 'Verified', color: 'text-good' },
  CORRECTED: { ok: 'corrected', label: 'Corrected', color: 'text-changed' },
  NEEDS_CHECK: { ok: 'check', label: 'Needs check', color: 'text-check' },
  NOT_FOUND: { ok: null, label: 'Not found', color: 'text-muted' },
}

export function TermStatus({ status }) {
  const { ok, label, color } = looks[status]
  return (
    <span className={`flex gap-1.5 ${color}`}>
      <span aria-hidden="true">
        <StatusMark ok={ok} />
      </span>
      <span className="mt-0.5">{label}</span>
    </span>
  )
}

export function Terms({ filing, selected, onSelect, changed, outcome, onChanged }) {
  const [editing, setEditing] = useState(null)
  const mayCorrect = useMay('ANALYST') && filing.status === 'IN_REVIEW'
  const terms = filing.groups.flatMap((group) => group.terms)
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
      {filing.groups.map((group) => (
        <section key={group.title} aria-label={group.title}>
          <h2 className="mt-6 mb-2 text-lg font-bold">{group.title}</h2>
          <ul className="divide-y divide-line overflow-hidden rounded-lg border border-line">
            {group.terms.map((term) => (
              <li key={term.name}>
                <div className="flex items-start">
                  <Term term={term} isSelected={term === selected} onSelect={onSelect} />
                  {mayCorrect && (
                    <button
                      type="button"
                      aria-label={`Edit ${term.label}`}
                      aria-expanded={editing === term.name}
                      onClick={() => setEditing(editing === term.name ? null : term.name)}
                      className="min-h-11 flex-none cursor-pointer px-4 py-3 text-sm underline underline-offset-4 -outline-offset-2"
                    >
                      Edit
                    </button>
                  )}
                </div>
                {mayCorrect && editing === term.name && (
                  <CorrectTerm
                    filing={filing}
                    term={term}
                    onSaved={() => onChanged(term.name)}
                    onClose={() => setEditing(null)}
                  />
                )}
                {mayCorrect && editing !== term.name && changed?.name === term.name && (
                  <Change
                    before={changed.before}
                    after={outcome}
                    onClose={() => onChanged(null)}
                  />
                )}
              </li>
            ))}
          </ul>
        </section>
      ))}
    </>
  )
}

function Term({ term, isSelected, onSelect }) {
  const value = display(term)
  const fix = term.correction
  const content = (
    <>
      <span className="flex flex-wrap items-baseline justify-between gap-x-4">
        <span className="text-muted">{term.label}</span>
        {value && <span className="min-w-0 text-right font-semibold wrap-anywhere">{value}</span>}
      </span>
      <span className="mt-1 flex flex-wrap justify-between gap-x-4 text-sm">
        <TermStatus status={term.status} />
        {term.page && <span className="mt-0.5 text-muted">Page {term.page}</span>}
      </span>
      {term.note && <span className="mt-1 block text-sm">{term.note}</span>}
      {fix && (
        <span className="mt-1 block text-sm wrap-anywhere">
          {fix.by}: {fix.reason}
        </span>
      )}
      {term.quote && (isSelected || !term.page) && (
        <span className="mt-2 block border-l-2 border-line pl-3 text-sm wrap-anywhere text-muted">
          {term.page ? '' : 'The AI wrote: '}“{term.quote}”
        </span>
      )}
    </>
  )
  // Without a page there is nothing to open.
  if (!term.page) return <div className="min-w-0 flex-1 px-4 py-3">{content}</div>
  return (
    <button
      type="button"
      aria-pressed={isSelected}
      onClick={() => onSelect(term)}
      className="block min-w-0 flex-1 cursor-pointer px-4 py-3 text-left -outline-offset-2 hover:bg-panel aria-pressed:bg-panel aria-pressed:shadow-[inset_4px_0_0_var(--color-ink)]"
    >
      {content}
    </button>
  )
}
