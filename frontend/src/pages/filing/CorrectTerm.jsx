import { useState } from 'react'
import { useChange } from '../../api'
import { button, input } from '../../components/looks'

const examples = {
  money: 'For example 1,800 or 18,000 crore.',
  count: 'For example 10,00,00,000.',
  percent: 'For example 24.31.',
}

/** The form under a term. The value is checked by the server, which knows every format. */
export function CorrectTerm({ filing, term, onSaved, onSearch, onClose }) {
  const change = useChange(filing.id)
  const [value, setValue] = useState(term.value ?? (term.kind === 'ratio' ? '/' : ''))
  const [notStated, setNotStated] = useState(false)
  const [reason, setReason] = useState('')
  // The version this person is looking at. After a refusal, that is the one loaded since.
  const [seen, setSeen] = useState(filing.version)

  function save(event) {
    event.preventDefault()
    change.mutate(
      {
        method: 'PUT',
        path: `/terms/${term.name}`,
        body: { version: seen ?? filing.version, value: notStated ? null : value, reason },
      },
      {
        onSuccess: () => {
          onSaved()
          onClose()
        },
        onError: (error) => error.status === 409 && setSeen(null),
      },
    )
  }

  return (
    <form
      aria-label={`Edit ${term.label}`}
      onSubmit={save}
      className="space-y-4 border-t border-line bg-panel px-4 py-4"
    >
      <Value term={term} value={value} onChange={setValue} disabled={notStated} />
      <label className="flex min-h-11 items-center gap-2.5">
        <input
          type="checkbox"
          checked={notStated}
          onChange={(event) => setNotStated(event.target.checked)}
          className="size-5 accent-ink"
        />
        The filing doesn't state this
      </label>
      <div>
        <label htmlFor="reason" className="mb-1 block text-sm font-semibold">
          Reason
        </label>
        <input
          id="reason"
          value={reason}
          onChange={(event) => setReason(event.target.value)}
          required
          maxLength={1000}
          autoComplete="off"
          aria-describedby="reason-note"
          className={input}
        />
        <p id="reason-note" className="mt-1 text-sm text-muted">
          Goes into the history, with your name.
        </p>
      </div>
      {change.error && (
        <p role="alert" className="text-bad">
          {change.error.message}
        </p>
      )}
      <div className="flex flex-wrap gap-3">
        <button type="submit" disabled={change.isPending} className={button.main}>
          Save
        </button>
        <button type="button" onClick={onClose} className={button.plain}>
          Cancel
        </button>
      </div>
      {!term.correction && (
        <button
          type="button"
          onClick={onSearch}
          className="min-h-11 cursor-pointer text-sm underline underline-offset-4"
        >
          Let the agent search again instead
        </button>
      )}
    </form>
  )
}

function Value({ term, value, onChange, disabled }) {
  const props = { autoFocus: true, required: true, disabled, className: input }
  if (term.kind === 'ratio') {
    const [buys, per] = value.split('/')
    const part = { ...props, inputMode: 'decimal', autoComplete: 'off' }
    const isBuyback = term.name === 'small_ratio' || term.name === 'general_ratio'
    return (
      <fieldset>
        <legend className="mb-1 text-sm font-semibold">Correct value</legend>
        <div className="grid grid-cols-[1fr_auto_1fr_auto] items-center gap-2">
          <input
            {...part}
            aria-label={isBuyback ? 'Shares bought' : 'New shares'}
            value={buys}
            onChange={(event) => onChange(`${event.target.value}/${per}`)}
          />
          <span className="text-sm">for every</span>
          <input
            {...part}
            autoFocus={false}
            aria-label="Shares held"
            value={per}
            onChange={(event) => onChange(`${buys}/${event.target.value}`)}
          />
          <span className="text-sm">held</span>
        </div>
      </fieldset>
    )
  }

  const field = {
    ...props,
    id: 'correct-value',
    value,
    onChange: (event) => onChange(event.target.value),
  }
  return (
    <div>
      <label htmlFor="correct-value" className="mb-1 block text-sm font-semibold">
        Correct value
      </label>
      {term.kind === 'yes_no' ? (
        <select {...field}>
          <option value="">Choose</option>
          <option value="yes">Yes</option>
          <option value="no">No</option>
        </select>
      ) : (
        <input
          {...field}
          type={term.kind === 'date' ? 'date' : 'text'}
          autoComplete="off"
          aria-describedby={examples[term.kind] && 'correct-value-note'}
        />
      )}
      {examples[term.kind] && (
        <p id="correct-value-note" className="mt-1 text-sm text-muted">
          {examples[term.kind]}
        </p>
      )}
    </div>
  )
}
