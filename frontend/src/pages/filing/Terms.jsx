import { useState } from 'react'
import { useMay } from '../../api'
import { StatusMark } from '../../components/StatusMark'
import { eventTypes } from '../../eventTypes'
import { Change } from './Change'
import { CorrectTerm } from './CorrectTerm'
import { SearchAgain, SearchResult } from './SearchAgain'
import { Shortcuts } from './Shortcuts'
import { display } from './value'

const looks = {
  VERIFIED: { ok: true, label: 'Verified', color: 'text-good' },
  CORRECTED: { ok: 'corrected', label: 'Corrected', color: 'text-changed' },
  NEEDS_CHECK: { ok: 'check', label: 'Needs check', color: 'text-check' },
  NOT_FOUND: { ok: null, label: 'Not found', color: 'text-muted' },
}

export const termStatuses = Object.keys(looks)

/** The status of one term, or how many terms have it. */
export function TermStatus({ status, count }) {
  const { ok, label, color } = looks[status]
  return (
    <span className={`flex gap-1.5 ${color}`}>
      <span aria-hidden="true">
        <StatusMark ok={ok} />
      </span>
      <span className="mt-0.5">{count ? `${count} ${label.toLowerCase()}` : label}</span>
    </span>
  )
}

const action =
  'min-h-11 cursor-pointer px-4 py-2 text-sm underline underline-offset-4 -outline-offset-2'

const needsPerson = ({ status }) => status === 'NEEDS_CHECK' || status === 'NOT_FOUND'

export function Terms({ filing, selected, point, onSelect, changed, outcome, onChanged }) {
  const [open, setOpen] = useState(null) // the form under a term: { name, form }
  const [kept, setKept] = useState([]) // terms of the first section that someone worked on
  const mayCorrect = useMay('ANALYST') && filing.status === 'IN_REVIEW'
  const terms = filing.groups.flatMap((group) => group.terms)
  if (terms.every((term) => term.status === 'NOT_FOUND')) {
    return (
      <p>
        None of the terms were found. CAACE read this as: {eventTypes[filing.event_type].name}. If it
        is something else, upload the file again and choose its type.
      </p>
    )
  }

  // Terms that wait for a person come first. Once settled, they stay there until someone leaves
  // this tab. Otherwise a form, or what it changed, would jump away.
  const isInReview = filing.status === 'IN_REVIEW' || filing.status === 'SEARCHING'
  const first = terms.filter(
    (term) => isInReview && (needsPerson(term) || kept.includes(term.name)),
  )
  const groups = [
    { title: 'Check these first', terms: first },
    ...filing.groups.map(({ title, terms }) => ({
      title,
      terms: terms.filter((term) => !first.includes(term)),
    })),
  ].filter(({ terms }) => terms.length)
  const listed = groups.flatMap((group) => group.terms)

  const focus = (name) => document.getElementById(`term-${name}`)?.focus({ preventScroll: true })
  function goTo(term) {
    if (!term) return
    onSelect(term)
    const row = document.getElementById(`term-${term.name}`)
    row.focus({ preventScroll: true })
    row.scrollIntoView({ block: 'nearest' })
  }
  const at = listed.indexOf(selected)
  const actions = {
    j: () => goTo(listed[at + 1]),
    k: () => goTo(listed[at - 1]),
    n: () => goTo([...listed.slice(at + 1), ...listed].find(needsPerson)),
    e: () => mayCorrect && selected && toggle(selected, 'edit'),
  }

  const isOpen = (term, form) => open?.name === term.name && open.form === form
  function toggle(term, form) {
    setOpen(isOpen(term, form) ? null : { name: term.name, form })
    if (first.includes(term)) setKept([...kept, term.name])
  }
  function close(term) {
    setOpen(null)
    focus(term.name)
  }

  return (
    <>
      <div className="flex flex-wrap items-center justify-between gap-x-4">
        <p>Choose a term to see it in the filing.</p>
        <Shortcuts actions={actions} />
      </div>
      {groups.map((group) => (
        <section key={group.title} aria-label={group.title}>
          <h2 className="mt-5 mb-2 text-lg font-bold">{group.title}</h2>
          <ul className="divide-y divide-line overflow-hidden rounded-lg border border-line">
            {group.terms.map((term) => (
              <li key={term.name}>
                <div className="flex items-start">
                  <Term term={term} isSelected={term === selected} onSelect={onSelect} />
                  {(mayCorrect || term.conflict) && (
                    <div className="flex flex-none flex-col items-end">
                      {term.conflict && (
                        <button
                          type="button"
                          aria-label={`Show page ${term.conflict.page}, which gives another value of ${term.label}`}
                          aria-pressed={term.conflict === point}
                          onClick={() => onSelect(term.conflict)}
                          className={`${action} aria-pressed:font-semibold`}
                        >
                          Show page {term.conflict.page}
                        </button>
                      )}
                      {(mayCorrect ? formsFor(term) : []).map(([form, name, label]) => (
                        <button
                          key={form}
                          type="button"
                          aria-label={label}
                          aria-expanded={isOpen(term, form)}
                          onClick={() => toggle(term, form)}
                          className={action}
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
                    onSearch={() => toggle(term, 'search')}
                    onClose={() => close(term)}
                  />
                )}
                {mayCorrect && isOpen(term, 'search') && (
                  <SearchAgain
                    filing={filing}
                    term={term}
                    onSent={() => {
                      onChanged(null)
                      close(term)
                    }}
                    onClose={() => close(term)}
                  />
                )}
                {open?.name !== term.name && <SearchResult filing={filing} term={term} />}
                {mayCorrect && open?.name !== term.name && changed?.name === term.name && (
                  <Change
                    before={changed.before}
                    after={outcome}
                    onClose={() => {
                      onChanged(null)
                      focus(term.name)
                    }}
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
function formsFor(term) {
  const { label } = term
  const edit = ['edit', 'Edit', `Edit ${label}`]
  return needsPerson(term) ? [edit, ['search', 'Search again', `Search again for ${label}`]] : [edit]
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
  const id = `term-${term.name}`
  const selectedLook = 'bg-panel shadow-[inset_4px_0_0_var(--color-ink)]'
  if (!term.page) {
    // There is nothing to open, but the shortcuts come by here too.
    return (
      <div
        id={id}
        tabIndex={-1}
        className={`min-w-0 flex-1 px-4 py-3 -outline-offset-2 ${isSelected ? selectedLook : ''}`}
      >
        {content}
      </div>
    )
  }
  return (
    <button
      id={id}
      type="button"
      aria-pressed={isSelected}
      onClick={() => onSelect(term)}
      className={`block min-w-0 flex-1 cursor-pointer px-4 py-3 text-left -outline-offset-2 hover:bg-panel ${isSelected ? selectedLook : ''}`}
    >
      {content}
    </button>
  )
}
