import { useRef, useState } from 'react'
import { Link, useParams } from 'react-router'
import { useFiling, useRetry } from '../api'
import { LoadError } from '../components/LoadError'
import { isWorking, statusNames } from '../filingStatus'
import { PageViewer } from './filing/PageViewer'
import { Steps } from './filing/Steps'
import { Terms } from './filing/Terms'

export function Filing() {
  const { id } = useParams()
  // The key gives every filing its own page number and selected term.
  return <FilingPage key={id} id={id} />
}

function FilingPage({ id }) {
  const { data: filing, error, refetch } = useFiling(id)
  const [view, setView] = useState({ page: 1, term: null })
  const viewer = useRef(null)

  if (error) return <LoadError error={error} onRetry={() => refetch()} />
  if (!filing) return <p role="status" className="text-muted">Loading filing…</p>

  const terms = filing.groups.flatMap((group) => group.terms)
  const selected = terms.find((term) => term.name === view.term)

  function select(term) {
    setView({ page: term.page, term: term.name })
    // On a phone the page is below the terms.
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
          {isWorking(filing) && <Steps status={filing.status} />}
          {filing.status === 'FAILED' && <Failure filing={filing} />}
          {terms.length > 0 && (
            <Terms groups={filing.groups} selected={selected} onSelect={select} />
          )}
        </div>
        <PageViewer
          ref={viewer}
          filing={filing}
          page={view.page}
          term={selected}
          onPage={(page) => setView((old) => ({ ...old, page }))}
        />
      </div>
    </div>
  )
}

function Failure({ filing }) {
  const retry = useRetry(filing.id)
  return (
    <div className="rounded-lg border border-bad/30 bg-bad-soft p-5">
      <h2 className="text-lg font-bold">This filing couldn't be read</h2>
      <p className="mt-1">{retry.error?.message ?? filing.failure_reason}</p>
      <button
        type="button"
        disabled={retry.isPending}
        onClick={() => retry.mutate()}
        className="mt-4 min-h-11 cursor-pointer rounded-md bg-ink px-4 font-semibold text-page disabled:opacity-60"
      >
        Try again
      </button>
    </div>
  )
}
