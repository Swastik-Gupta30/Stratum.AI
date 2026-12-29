import { Link, useSearchParams } from 'react-router'
import { useFilings, useMay } from '../api'
import { LoadError } from '../components/LoadError'
import { Loading } from '../components/Loading'
import { input } from '../components/looks'
import { FilingStatus } from '../components/StatusMark'
import { filters } from '../filingStatus'
import { Upload } from './filings/Upload'

const LISTED = 200 // the server's limit, in `list_filings`

const date = new Intl.DateTimeFormat('en-IN', { day: 'numeric', month: 'short', year: 'numeric' })

/** "OPEN_OFFER" becomes "Open offer" */
const words = (code) => code.charAt(0) + code.slice(1).toLowerCase().replaceAll('_', ' ')

export function Filings() {
  const filings = useFilings()
  const mayUpload = useMay('ANALYST')
  return (
    <>
      <title>Filings · CAACE</title>
      <h1 className="mb-6 text-3xl font-bold tracking-tight">Filings</h1>
      {mayUpload && <Upload />}
      <Content {...filings} mayUpload={mayUpload} />
    </>
  )
}

function Content({ data, error, refetch, mayUpload }) {
  if (error) return <LoadError error={error} onRetry={() => refetch()} />
  if (!data) return <Loading>Loading filings…</Loading>
  if (data.length === 0) {
    return (
      <div className="rounded-lg border border-line bg-panel px-6 py-14 text-center">
        <p className="text-lg font-semibold">No filings yet</p>
        <p className="mx-auto mt-1 max-w-md text-muted">
          {mayUpload
            ? 'Upload a letter of offer, or try the sample. CAACE finds its price, dates and ratios, and shows you where each one is in the PDF.'
            : 'Someone with the Analyst role has to upload a letter of offer first.'}
        </p>
      </div>
    )
  }
  return <List filings={data} />
}

const order = Object.values(filters).map(([, matches]) => matches)
const rank = (filing) => order.findIndex((matches) => matches(filing))

function List({ filings }) {
  // Both are in the address, so going back from a filing shows the same list.
  const [search, setSearch] = useSearchParams()
  const words = search.get('q') ?? ''
  const show = search.get('show') in filters ? search.get('show') : null

  const found = filings.filter(({ company_name, filename }) =>
    `${company_name ?? ''} ${filename}`.toLowerCase().includes(words.trim().toLowerCase()),
  )
  const listed = found
    .filter((filing) => !show || filters[show][1](filing))
    .toSorted((a, b) => rank(a) - rank(b)) // the newest stay first within each group

  /** The address with one part changed. */
  function change(name, value) {
    const next = new URLSearchParams(search)
    if (value) next.set(name, value)
    else next.delete(name)
    return next
  }

  return (
    <>
      <div className="mb-4 flex flex-wrap items-center gap-x-6 gap-y-3">
        <input
          type="search"
          aria-label="Search by company or file name"
          placeholder="Search by company"
          value={words}
          onChange={(event) => setSearch(change('q', event.target.value), { replace: true })}
          className={`${input} sm:max-w-72`}
        />
        <nav aria-label="Filter" className="flex flex-wrap gap-x-1">
          {[[null, ['All', () => true]], ...Object.entries(filters)].map(
            ([name, [label, matches]]) => (
              <Link
                key={label}
                to={`?${change('show', name)}`}
                replace
                preventScrollReset
                aria-current={name === show ? 'true' : undefined}
                className="flex min-h-11 items-center gap-1.5 rounded-md px-3 text-muted hover:text-ink aria-current:bg-panel aria-current:font-semibold aria-current:text-ink aria-current:shadow-[inset_0_0_0_1px_var(--color-control)]"
              >
                {label} <span className="tabular-nums">{found.filter(matches).length}</span>
              </Link>
            ),
          )}
        </nav>
      </div>
      <p role="status" className={listed.length ? 'sr-only' : 'rounded-lg border border-line p-6'}>
        {listed.length ? `${listed.length} listed` : 'No filing matches.'}{' '}
        {listed.length === 0 && (
          <Link to="?" replace className="font-semibold underline underline-offset-4">
            Show all
          </Link>
        )}
      </p>
      {listed.length > 0 && <Table filings={listed} />}
      {filings.length === LISTED && (
        <p className="mt-3 text-sm text-muted">Only the newest {LISTED} filings are listed.</p>
      )}
    </>
  )
}

function Table({ filings }) {
  return (
    <div className="overflow-hidden rounded-lg border border-line">
      <table className="w-full text-left">
        <thead className="bg-panel text-sm text-muted">
          <tr>
            <th scope="col" className="px-4 py-3 font-semibold">Company</th>
            <th scope="col" className="px-4 py-3 font-semibold max-md:hidden">Type</th>
            <th scope="col" className="px-4 py-3 font-semibold">Status</th>
            <th scope="col" className="px-4 py-3 font-semibold max-md:hidden">Added</th>
          </tr>
        </thead>
        <tbody>
          {filings.map((filing) => (
            <tr key={filing.id} className="border-t border-line align-baseline">
              <td className="px-4 py-1 font-semibold">
                <Link
                  to={`/filings/${filing.id}`}
                  className="flex min-h-11 items-center py-1 underline underline-offset-4 wrap-anywhere"
                >
                  {filing.company_name ?? filing.filename}
                </Link>
              </td>
              <td className="px-4 py-3 max-md:hidden">{words(filing.event_type)}</td>
              <td className="px-4 py-3">
                <FilingStatus filing={filing} />
                {filing.status === 'IN_REVIEW' && filing.to_check > 0 && (
                  <span className="mt-0.5 block text-sm text-muted">
                    {filing.to_check} {filing.to_check === 1 ? 'term' : 'terms'} to check
                  </span>
                )}
                {filing.failure_reason && (
                  <span className="mt-0.5 block text-sm wrap-anywhere text-bad">
                    {filing.failure_reason}
                  </span>
                )}
              </td>
              <td className="px-4 py-3 whitespace-nowrap max-md:hidden">
                {date.format(new Date(filing.created_at))}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
