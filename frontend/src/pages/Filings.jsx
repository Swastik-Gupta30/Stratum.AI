import { Link } from 'react-router'
import { useFilings, useMay } from '../api'
import { LoadError } from '../components/LoadError'
import { statusNames } from '../filingStatus'
import { Upload } from './filings/Upload'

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
      <Content {...filings} />
    </>
  )
}

function Content({ data, error, refetch }) {
  if (error) return <LoadError error={error} onRetry={() => refetch()} />
  if (!data) return <p role="status" className="text-muted">Loading filings…</p>
  if (data.length === 0) {
    return (
      <div className="rounded-lg border border-line bg-panel px-6 py-14 text-center">
        <p className="text-lg font-semibold">No filings yet</p>
        <p className="mx-auto mt-1 max-w-md text-muted">
          Once someone uploads a letter of offer, CAACE finds its price, dates and ratios, and
          shows you where each one is in the PDF.
        </p>
      </div>
    )
  }
  return (
    <div className="overflow-x-auto rounded-lg border border-line">
      <table className="w-full text-left">
        <thead className="bg-panel text-sm text-muted">
          <tr>
            {['Company', 'Type', 'Status', 'Added'].map((heading) => (
              <th key={heading} scope="col" className="px-4 py-3 font-semibold">
                {heading}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {data.map((filing) => (
            <tr key={filing.id} className="border-t border-line align-baseline">
              <td className="min-w-40 px-4 py-1 font-semibold">
                <Link
                  to={`/filings/${filing.id}`}
                  className="flex min-h-11 items-center underline underline-offset-4 wrap-anywhere"
                >
                  {filing.company_name ?? filing.filename}
                </Link>
              </td>
              <td className="px-4 py-3">{words(filing.event_type)}</td>
              <td className="px-4 py-3">
                {statusNames[filing.status]}
                {filing.failure_reason && (
                  <span className="block text-sm text-bad">{filing.failure_reason}</span>
                )}
              </td>
              <td className="px-4 py-3 whitespace-nowrap">{date.format(new Date(filing.created_at))}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
