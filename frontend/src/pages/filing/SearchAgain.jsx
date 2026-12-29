import { useState } from 'react'
import { Link } from 'react-router'
import { useChange } from '../../api'
import { button, input } from '../../components/looks'
import { Spinner } from '../../components/StatusMark'
import { agentName } from './agentNames'

/** The form under a term that sends its agent back into the filing. */
export function SearchAgain({ filing, term, onSent, onClose }) {
  const change = useChange(filing.id)
  const [hint, setHint] = useState('')
  // As in CorrectTerm: after a refusal, the version loaded since.
  const [seen, setSeen] = useState(filing.version)

  function send(event) {
    event.preventDefault()
    change.mutate(
      {
        method: 'POST',
        path: `/terms/${term.name}/search`,
        body: { version: seen ?? filing.version, hint },
      },
      { onSuccess: onSent, onError: (error) => error.status === 409 && setSeen(null) },
    )
  }

  return (
    <form
      aria-label={`Search again for ${term.label}`}
      onSubmit={send}
      className="space-y-4 border-t border-line bg-panel px-4 py-4"
    >
      <div>
        <label htmlFor="hint" className="mb-1 block text-sm font-semibold">
          Hint for the agent
        </label>
        <input
          id="hint"
          value={hint}
          onChange={(event) => setHint(event.target.value)}
          autoFocus
          required
          maxLength={500}
          autoComplete="off"
          aria-describedby="hint-note"
          className={input}
        />
        <p id="hint-note" className="mt-1 text-sm text-muted">
          For example “Look at the table on page 12”. What the agent finds is checked like
          everything else. You can’t change this filing while it searches.
        </p>
      </div>
      {change.error && (
        <p role="alert" className="text-bad">
          {change.error.message}
        </p>
      )}
      <div className="flex flex-wrap gap-3">
        <button type="submit" disabled={change.isPending} className={button.main}>
          Search again
        </button>
        <button type="button" onClick={onClose} className={button.plain}>
          Cancel
        </button>
      </div>
    </form>
  )
}

/** Under a term: the search that is going on, or what the last one brought. */
export function SearchResult({ filing, term }) {
  const last = filing.history.find(
    ({ action, label }) =>
      label === term.label && (action === 'SEARCHED' || action === 'SEARCH_ENDED'),
  )
  if (!last || term.correction) return null
  return (
    <p role="status" className="border-t border-line bg-panel px-4 py-3 text-sm wrap-anywhere">
      {last.action === 'SEARCHED' ? (
        <span className="flex flex-wrap items-center gap-x-2">
          <Spinner />
          {filing.working ? `${agentName(filing, filing.working)} is working…` : 'Waiting to start…'}
          <Link to="?view=agents" replace preventScrollReset className="underline underline-offset-4">
            Watch the agents
          </Link>
        </span>
      ) : (
        <>
          <strong className="font-semibold">Searched again.</strong> {last.reason}
        </>
      )}
    </p>
  )
}
