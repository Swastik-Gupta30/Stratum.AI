import { useState } from 'react'
import { useMay } from '../../api'
import { StatusMark } from '../../components/StatusMark'
import { Change } from './Change'
import { CorrectTerm } from './CorrectTerm'
import { SearchAgain, SearchResult } from './SearchAgain'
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
  const [open, setOpen] = useState(null) // the form under a term: { name, form }
  const mayCorrect = useMay('ANALYST') && filing.status === 'IN_REVIEW'
  const isOpen = (term, form) => open?.name === term.name && open.form === form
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
                    <div className="flex flex-none flex-col items-end">
                      {formsFor(term).map(([form, name, label]) => (
                        <button
                          key={form}
                          type="button"
                          aria-label={label}
                          aria-expanded={isOpen(term, form)}
                          onClick={() => setOpen(isOpen(term, form) ? null : { name: term.name, form })}
                          className="min-h-11 cursor-pointer px-4 py-2 text-sm underline underline-offset-4 -outline-offset-2"
                        >
                          {name}
                        </button>
                      ))}
                    </div>
                  )}
                </div>
                {mayCorrect && isOpen(term, 'edit') && (
                  <CorrectTerm
                    filing={filing}
                    term={term}
                    onSaved={() => onChanged(term.name)}
                    onSearch={() => setOpen({ name: term.name, form: 'search' })}
                    onClose={() => setOpen(null)}
                  />
                )}
                {mayCorrect && isOpen(term, 'search') && (
                  <SearchAgain
                    filing={filing}
                    term={term}
                    onSent={() => {
                      onChanged(null)
                      setOpen(null)
                    }}
                    onClose={() => setOpen(null)}
                  />
                )}
                {open?.name !== term.name && <SearchResult filing={filing} term={term} />}
                {mayCorrect && open?.name !== term.name && changed?.name === term.name && (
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

/** A search is offered right away for open terms, and inside the edit form for the others. */
function formsFor({ label, status }) {
  const edit = ['edit', 'Edit', `Edit ${label}`]
  const isOpen = status === 'NEEDS_CHECK' || status === 'NOT_FOUND'
  return isOpen ? [edit, ['search', 'Search again', `Search again for ${label}`]] : [edit]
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
