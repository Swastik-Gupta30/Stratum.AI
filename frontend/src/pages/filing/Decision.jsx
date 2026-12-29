import { useState } from 'react'
import { useSearchParams } from 'react-router'
import { useChange, useMay } from '../../api'
import { Dialog } from '../../components/Dialog'
import { button, input } from '../../components/looks'
import { rupees, whole } from '../calculator/format'

/** Notes, and the buttons that end the review. `outcome` is null while it is being calculated. */
export function Decision({ filing, outcome }) {
  const mayWrite = useMay('ANALYST')
  const mayDecide = useMay('APPROVER')
  const [draft, setDraft] = useState(null) // null: nothing typed since the notes were saved
  const [asking, setAsking] = useState(null)

  const unsaved = draft !== null && draft.trim() !== filing.notes
  const labelsOf = (status) =>
    filing.groups
      .flatMap((group) => group.terms)
      .filter((term) => term.status === status)
      .map((term) => term.label)
      .join(', ')
  const unproven = labelsOf('NEEDS_CHECK')
  const missing = labelsOf('NOT_FOUND')
  const obstacle = unproven ? `First correct: ${unproven}.` : unsaved && 'Save your notes first.'

  if (!mayWrite && !filing.notes) return null
  return (
    <>
      <section className="mt-8 border-t border-line py-6">
        {mayWrite ? (
          <Notes filing={filing} draft={draft} onDraft={setDraft} unsaved={unsaved} />
        ) : (
          <>
            <h2 className="text-lg font-bold">Notes</h2>
            <p className="mt-1 whitespace-pre-line wrap-anywhere">{filing.notes}</p>
          </>
        )}
        {mayWrite && !mayDecide && (
          <p className="mt-4 text-sm text-muted">Someone with the Approver role decides.</p>
        )}
      </section>
      {mayDecide && (
        <section
          aria-label="Decision"
          className="sticky bottom-0 z-10 -mx-1 flex flex-wrap items-center gap-x-4 gap-y-1 border-t border-line bg-page px-1 py-3"
        >
          <div className="flex gap-3">
            <button
              type="button"
              disabled={!!obstacle || !outcome}
              aria-describedby="obstacle"
              onClick={() => setAsking('approve')}
              className={button.main}
            >
              Approve
            </button>
            <button type="button" onClick={() => setAsking('reject')} className={button.danger}>
              Reject
            </button>
          </div>
          <p id="obstacle" className="min-w-0 flex-1 basis-40 text-sm text-muted">
            {obstacle || (missing ? `Not found: ${missing}.` : 'Every term is settled.')}
          </p>
        </section>
      )}
      {asking === 'approve' && (
        <Approve filing={filing} outcome={outcome} onClose={() => setAsking(null)} />
      )}
      {asking === 'reject' && <Reject filing={filing} onClose={() => setAsking(null)} />}
    </>
  )
}

function Notes({ filing, draft, onDraft, unsaved }) {
  const change = useChange(filing.id)
  const [seen, setSeen] = useState(null) // the version when typing began
  return (
    <form
      onSubmit={(event) => {
        event.preventDefault()
        change.mutate(
          {
            method: 'PUT',
            path: '/notes',
            body: { version: seen ?? filing.version, notes: draft },
          },
          {
            onSuccess: () => onDraft(null),
            onSettled: () => setSeen(null),
          },
        )
      }}
    >
      <label htmlFor="notes" className="mb-2 block text-lg font-bold">
        Notes
      </label>
      <textarea
        id="notes"
        rows={3}
        maxLength={5000}
        value={draft ?? filing.notes}
        onChange={(event) => {
          onDraft(event.target.value)
          setSeen((old) => old ?? filing.version)
        }}
        aria-describedby="notes-note"
        className={`${input} h-auto py-2`}
      />
      <p id="notes-note" className="mt-1 text-sm text-muted">
        They are printed in the report.
      </p>
      {change.error && (
        <p role="alert" className="mt-2 text-bad">
          {change.error.message}
        </p>
      )}
      {unsaved && (
        <button type="submit" disabled={change.isPending} className={`mt-3 ${button.plain}`}>
          Save notes
        </button>
      )}
    </form>
  )
}

function Buttons({ label, look, isPending, onClose }) {
  return (
    <div className="mt-6 flex flex-wrap gap-3">
      <button type="submit" disabled={isPending} className={look}>
        {label}
      </button>
      <button type="button" onClick={onClose} className={button.plain}>
        Cancel
      </button>
    </div>
  )
}

function Approve({ filing, outcome, onClose }) {
  const change = useChange(filing.id)
  const [, setSearch] = useSearchParams()
  // What was on the screen when the question came up is what gets approved.
  const [seen] = useState({ version: filing.version, outcome })
  const { result, investor } = seen.outcome
  return (
    <Dialog title="Approve this filing?" onClose={onClose}>
      <form
        onSubmit={(event) => {
          event.preventDefault()
          change.mutate(
            {
              method: 'POST',
              path: '/approve',
              body: { version: seen.version, investor },
            },
            // Opens the report as soon as it is written.
            { onSuccess: () => setSearch({ view: 'report' }, { replace: true }) },
          )
        }}
      >
        <p className="mt-2">
          CAACE then writes the report. After that, nothing in this filing can be changed.
        </p>
        <p className="mt-2">
          {result
            ? `The outcome is shown for an investor with ${whole(investor.shares_held)} shares${investor.market_price ? ` and a market price of ${rupees(investor.market_price)}` : ''}.`
            : 'The report will have no outcome, because some values are missing. The Outcome tab lists them.'}
        </p>
        {change.error && (
          <p role="alert" className="mt-3 text-bad">
            {change.error.message}
          </p>
        )}
        <Buttons label="Approve" look={button.main} isPending={change.isPending} onClose={onClose} />
      </form>
    </Dialog>
  )
}

function Reject({ filing, onClose }) {
  const change = useChange(filing.id)
  const [version] = useState(filing.version)
  return (
    <Dialog title="Reject this filing?" onClose={onClose}>
      <form
        onSubmit={(event) => {
          event.preventDefault()
          const reason = new FormData(event.currentTarget).get('reason')
          change.mutate({ method: 'POST', path: '/reject', body: { version, reason } })
        }}
      >
        <p className="mt-2">It gets no report, and this can't be undone.</p>
        <label htmlFor="rejection" className="mt-4 mb-1 block text-sm font-semibold">
          Reason
        </label>
        <textarea
          id="rejection"
          name="reason"
          rows={3}
          required
          maxLength={5000}
          className={`${input} h-auto py-2`}
        />
        {change.error && (
          <p role="alert" className="mt-3 text-bad">
            {change.error.message}
          </p>
        )}
        <Buttons label="Reject" look={button.danger} isPending={change.isPending} onClose={onClose} />
      </form>
    </Dialog>
  )
}
