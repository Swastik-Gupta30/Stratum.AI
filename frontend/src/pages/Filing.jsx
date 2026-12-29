import { useMemo, useRef, useState } from 'react'
import { Link, useParams, useSearchParams } from 'react-router'
import { useFiling, useMay, useOutcome, useRetry } from '../api'
import { LoadError } from '../components/LoadError'
import { button } from '../components/looks'
import { isWorking, statusNames } from '../filingStatus'
import { useSettled } from '../useSettled'
import { empty, investorSection, toRequest } from './calculator/fields'
import { Checks } from './calculator/Details'
import { Agents } from './filing/Agents'
import { Ask } from './filing/Ask'
import { Decision } from './filing/Decision'
import { History } from './filing/History'
import { Outcome } from './filing/Outcome'
import { PageViewer } from './filing/PageViewer'
import { Report } from './filing/Report'
import { Terms } from './filing/Terms'
import { Working } from './filing/Working'

const viewNames = {
  report: 'Report',
  terms: 'Terms',
  outcome: 'Outcome',
  checks: 'Checks',
  ask: 'Ask',
  agents: 'Agents',
  history: 'History',
}

function viewsOf(filing) {
  if (filing.groups.length === 0) return []
  if (filing.status === 'COMPLETED') return ['report', 'terms', 'ask', 'agents', 'history']
  if (filing.report) return ['terms', 'ask', 'agents', 'history'] // approved, but the report isn't written yet
  return ['terms', 'outcome', 'checks', 'ask', 'agents', 'history']
}

export function Filing() {
  const { id } = useParams()
  // The key gives every filing its own page number, selected term and investor.
  return <FilingPage key={id} id={id} />
}

const noInvestor = Object.fromEntries(
  investorSection.fields.map(({ name }) => [name, empty[name]]),
)

function FilingPage({ id }) {
  const { data: filing, error, refetch } = useFiling(id)
  const [shown, setShown] = useState({ page: 1, term: null, point: null })
  const [changed, setChanged] = useState(null) // the last correction: { name, before }
  const viewer = useRef(null)
  const [search] = useSearchParams()

  // The investor starts as the filing's example. What someone types stays on top of that.
  const [typed, setTyped] = useState({})
  const example = filing?.example_investor
  const investor = useMemo(() => ({ ...noInvestor, ...example, ...typed }), [example, typed])
  const settled = useSettled(investor, 250)
  const request = useMemo(() => toRequest(settled), [settled])
  const outcome = useOutcome(filing, request)
  const outdated = investor !== settled || outcome.isPlaceholderData

  if (error) return <LoadError error={error} onRetry={() => refetch()} />
  if (!filing) return <p role="status" className="text-muted">Loading filing…</p>

  const terms = filing.groups.flatMap((group) => group.terms)
  const points = filing.questions.flatMap((question) => question.points ?? [])
  const selected = terms.find((term) => term.name === shown.term)
  const point = points.find((point) => keyOf(point) === shown.point)
  const views = viewsOf(filing)
  const view = views.includes(search.get('view')) ? search.get('view') : views[0]

  /** Opens the place in the PDF of a term, or of a statement in an answer. */
  function select(source) {
    setShown({ page: source.page, term: source.name, point: source.name ? null : keyOf(source) })
    // On a phone the page is below.
    if (window.matchMedia('(width < 64rem)').matches) viewer.current.scrollIntoView()
  }

  const title = filing.company_name ?? filing.filename
  return (
    <div data-wide>
      <title>{`${title} · CAACE`}</title>
      <Link
        to="/filings"
        className="inline-flex min-h-11 items-center underline underline-offset-4"
      >
        All filings
      </Link>
      <h1 className="text-3xl font-bold tracking-tight wrap-anywhere">{title}</h1>
      <p className="mt-1 mb-6 text-muted wrap-anywhere">
        {filing.company_name && `${filing.filename} · `}
        {filing.page_count} {filing.page_count === 1 ? 'page' : 'pages'} ·{' '}
        {statusNames[filing.status]}
      </p>
      <div className="grid grid-cols-1 items-start gap-8 lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)]">
        <div id="terms">
          {isWorking(filing) && filing.status !== 'SEARCHING' && <Working filing={filing} />}
          {filing.status === 'FAILED' && <Failure filing={filing} />}
          {filing.status === 'REJECTED' && <Rejection filing={filing} />}
          {views.length > 0 && <Tabs views={views} current={view} />}
          {view === 'report' && <Report filing={filing} />}
          {view === 'terms' && (
            <Terms
              filing={filing}
              selected={selected}
              onSelect={select}
              changed={changed}
              outcome={outdated ? null : outcome.data}
              onChanged={(name) => setChanged(name && { name, before: outcome.data })}
            />
          )}
          {view === 'outcome' && (
            <Outcome
              outcome={outcome}
              outdated={outdated}
              investor={investor}
              onChange={(name, value) => setTyped((old) => ({ ...old, [name]: value }))}
            />
          )}
          {view === 'checks' && outcome.data && <Checks checks={outcome.data.checks} />}
          {view === 'ask' && <Ask filing={filing} selected={point} onSelect={select} />}
          {view === 'agents' && <Agents filing={filing} />}
          {view === 'history' && <History events={filing.history} />}
          {filing.status === 'IN_REVIEW' && (
            <Decision filing={filing} outcome={outdated ? null : outcome.data} />
          )}
        </div>
        <PageViewer
          ref={viewer}
          filing={filing}
          page={shown.page}
          term={selected ?? point}
          onPage={(page) => setShown((old) => ({ ...old, page }))}
        />
      </div>
    </div>
  )
}

/** Loading the filing again gives new objects, so a statement is known by its words. */
const keyOf = ({ text, quote }) => `${text} ${quote}`

function Tabs({ views, current }) {
  return (
    <nav aria-label="Parts of this filing" className="mb-5 flex flex-wrap border-b border-line">
      {views.map((view) => (
        <Link
          key={view}
          to={`?view=${view}`}
          replace
          preventScrollReset
          aria-current={view === current ? 'page' : undefined}
          className="-mb-px flex min-h-11 items-center border-b-3 border-transparent px-3 text-muted hover:text-ink aria-[current=page]:border-ink aria-[current=page]:font-semibold aria-[current=page]:text-ink"
        >
          {viewNames[view]}
        </Link>
      ))}
    </nav>
  )
}

function Failure({ filing }) {
  const retry = useRetry(filing.id)
  const mayRetry = useMay('ANALYST')
  return (
    <div className="mb-6 rounded-lg border border-bad/30 bg-bad-soft p-5">
      <h2 className="text-lg font-bold">
        {filing.report ? "The report couldn't be written" : "This filing couldn't be read"}
      </h2>
      <p className="mt-1">{retry.error?.message ?? filing.failure_reason}</p>
      {mayRetry && (
        <button
          type="button"
          disabled={retry.isPending}
          onClick={() => retry.mutate()}
          className={`mt-4 ${button.main}`}
        >
          Try again
        </button>
      )}
    </div>
  )
}

function Rejection({ filing }) {
  const { by, reason } = filing.history.find((event) => event.action === 'REJECTED')
  return (
    <div className="mb-6 rounded-lg border border-line bg-panel p-5">
      <h2 className="text-lg font-bold">Rejected by {by}</h2>
      <p className="mt-1 wrap-anywhere">{reason}</p>
    </div>
  )
}
