import { useLayoutEffect, useMemo, useRef, useState } from 'react'
import { Link, useParams, useSearchParams } from 'react-router'
import { useFiling, useMay, useOutcome, useRetry } from '../api'
import { LoadError } from '../components/LoadError'
import { Loading } from '../components/Loading'
import { button } from '../components/looks'
import { FilingStatus } from '../components/StatusMark'
import { duration, isWorking, readingTime } from '../filingStatus'
import { eventTypes } from '../eventTypes'
import { useSettled } from '../useSettled'
import { toRequest } from './calculator/fields'
import { Checks } from './calculator/Details'
import { Agents } from './filing/Agents'
import { Ask } from './filing/Ask'
import { Audit } from './filing/Audit'
import { Decision } from './filing/Decision'
import { History } from './filing/History'
import { Outcome } from './filing/Outcome'
import { PageViewer } from './filing/PageViewer'
import { Report } from './filing/Report'
import { Terms, TermStatus, termStatuses } from './filing/Terms'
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

/** Every input that a filing of this type has, still empty. */
const noInvestor = (type) =>
  Object.fromEntries((eventTypes[type]?.investor ?? []).map(({ name }) => [name, '']))

function FilingPage({ id }) {
  const { data: filing, error, refetch } = useFiling(id)
  const [shown, setShown] = useState({ page: 1, term: null, point: null })
  const [changed, setChanged] = useState(null) // the last correction: { name, before }
  const [pane, showPane] = usePane()
  const [search] = useSearchParams()

  // The investor starts as the filing's example. What someone types stays on top of that.
  const [typed, setTyped] = useState({})
  const example = filing?.example_investor
  const type = filing?.event_type
  const investor = useMemo(
    () => ({ ...noInvestor(type), ...example, ...typed }),
    [type, example, typed],
  )
  const settled = useSettled(investor, 250)
  const request = useMemo(() => toRequest(settled), [settled])
  const outcome = useOutcome(filing, request)
  const outdated = investor !== settled || outcome.isPlaceholderData

  if (error) return <LoadError error={error} onRetry={() => refetch()} />
  if (!filing) return <Loading>Loading filing…</Loading>

  const terms = filing.groups.flatMap((group) => group.terms)
  // Other places than a term's own quote: statements of the agents, and where the filing gives
  // another value for a term.
  const points = [
    ...[...filing.questions, ...filing.audits].flatMap(({ points }) => points ?? []),
    ...terms.flatMap((term) => term.conflict ?? []),
  ]
  const selected = terms.find((term) => term.name === shown.term)
  const point = points.find((point) => keyOf(point) === shown.point)
  const views = viewsOf(filing)
  const view = views.includes(search.get('view')) ? search.get('view') : views[0]

  /** Opens the place in the PDF of a term or of a point. */
  function select(source) {
    setShown((old) => ({
      page: source.page ?? old.page, // a term that wasn't found has no page
      term: source.name,
      point: source.name ? null : keyOf(source),
    }))
    if (source.page) showPane('pdf')
  }

  const title = filing.company_name ?? filing.filename
  return (
    <div data-wide>
      <title>{`${title} · CAACE`}</title>
      <Link
        to="/filings"
        className="inline-flex min-h-11 items-center underline underline-offset-4 print:hidden"
      >
        All filings
      </Link>
      <Header filing={filing} title={title} terms={terms} />
      <Panes pane={pane} onChange={showPane} />
      <div className="grid grid-cols-1 items-start gap-8 lg:grid-cols-[minmax(0,6fr)_minmax(0,7fr)]">
        <div className={pane === 'pdf' ? 'max-lg:hidden' : ''}>
          {isWorking(filing) && filing.status !== 'SEARCHING' && <Working filing={filing} />}
          {filing.status === 'FAILED' && <Failure filing={filing} />}
          {filing.status === 'REJECTED' && <Rejection filing={filing} />}
          {views.length > 0 && <Tabs views={views} current={view} />}
          {view === 'report' && <Report filing={filing} />}
          {view === 'terms' && (
            <Terms
              filing={filing}
              selected={selected}
              point={point}
              onSelect={select}
              changed={changed}
              outcome={outdated ? null : outcome.data}
              onChanged={(name) => setChanged(name && { name, before: outcome.data })}
            />
          )}
          {view === 'outcome' && (
            <Outcome
              eventType={type}
              outcome={outcome}
              outdated={outdated}
              investor={investor}
              onChange={(name, value) => setTyped((old) => ({ ...old, [name]: value }))}
            />
          )}
          {view === 'checks' && outcome.data && (
            <Checks checks={outcome.data.checks}>
              {(check) => <Audit filing={filing} check={check} selected={point} onSelect={select} />}
            </Checks>
          )}
          {view === 'ask' && <Ask filing={filing} selected={point} onSelect={select} />}
          {view === 'agents' && <Agents filing={filing} />}
          {view === 'history' && <History events={filing.history} />}
          {filing.status === 'IN_REVIEW' && (
            <Decision filing={filing} outcome={outdated ? null : outcome.data} />
          )}
        </div>
        <PageViewer
          filing={filing}
          page={shown.page}
          term={selected ?? point}
          onPage={(page) => setShown((old) => ({ ...old, page }))}
          className={pane === 'pdf' ? '' : 'max-lg:hidden'}
        />
      </div>
    </div>
  )
}

/**
 * On a phone or a tablet, either the details or the PDF are shown. Going back to the details
 * leads to the place where one left them.
 */
function usePane() {
  const [pane, setPane] = useState('details')
  const left = useRef(0)
  useLayoutEffect(() => {
    if (pane === 'details' && left.current) window.scrollTo(0, left.current)
  }, [pane])
  function showPane(next) {
    if (!window.matchMedia('(width < 64rem)').matches) return // both are there
    if (pane === 'details') left.current = window.scrollY
    setPane(next)
  }
  return [pane, showPane]
}

function Panes({ pane, onChange }) {
  return (
    <div
      role="group"
      aria-label="Show"
      className="sticky top-0 z-10 -mx-1 mb-5 grid grid-cols-2 gap-1 bg-page px-1 py-2 lg:hidden print:hidden"
    >
      {[
        ['details', 'Details'],
        ['pdf', 'PDF'],
      ].map(([name, label]) => (
        <button
          key={name}
          type="button"
          aria-pressed={pane === name}
          onClick={() => onChange(name)}
          className="min-h-11 cursor-pointer rounded-md border border-control font-semibold aria-pressed:bg-ink aria-pressed:text-page"
        >
          {label}
        </button>
      ))}
    </div>
  )
}

function Header({ filing, title, terms }) {
  const { start, end } = readingTime(filing)
  return (
    <header className="mb-6">
      <h1 className="text-3xl font-bold tracking-tight wrap-anywhere">{title}</h1>
      <p className="mt-1 text-muted wrap-anywhere">
        {eventTypes[filing.event_type].name} · {filing.company_name && `${filing.filename} · `}
        {filing.page_count} {filing.page_count === 1 ? 'page' : 'pages'}
        {start && end && ` · read in ${duration(start, end)}`}
      </p>
      <div className="mt-3 flex flex-wrap items-center gap-x-6 gap-y-2">
        <strong className="font-semibold">
          <FilingStatus filing={filing} />
        </strong>
        {terms.length > 0 && (
          <ul aria-label="Terms" className="flex flex-wrap gap-x-5 gap-y-1 text-sm">
            {termStatuses
              .map((status) => [status, terms.filter((term) => term.status === status).length])
              .filter(([, count]) => count)
              .map(([status, count]) => (
                <li key={status}>
                  <TermStatus status={status} count={count} />
                </li>
              ))}
          </ul>
        )}
      </div>
    </header>
  )
}

/** Loading the filing again gives new objects, so a statement is known by its words. */
const keyOf = ({ text, quote }) => `${text} ${quote}`

function Tabs({ views, current }) {
  return (
    <nav aria-label="Parts of this filing" className="mb-5 flex flex-wrap border-b border-line print:hidden">
      {views.map((view) => (
        <Link
          key={view}
          to={`?view=${view}`}
          replace
          preventScrollReset
          aria-current={view === current ? 'page' : undefined}
          className="-mb-px flex min-h-11 items-center border-b-3 border-transparent px-1.5 text-[0.9375rem] text-muted sm:px-2 sm:text-base hover:text-ink aria-[current=page]:border-ink aria-[current=page]:font-semibold aria-[current=page]:text-ink"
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
