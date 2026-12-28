import { useFilings } from '../api'
import { LoadError } from '../components/LoadError'

const date = new Intl.DateTimeFormat('en-IN', { day: 'numeric', month: 'short', year: 'numeric' })

/** "IN_REVIEW" becomes "In review" */
const words = (code) => code.charAt(0) + code.slice(1).toLowerCase().replaceAll('_', ' ')

export function Filings() {
  const filings = useFilings()
  return (
    <>
      <title>Filings · CAACE</title>
      <h1 className="mb-6 text-3xl font-bold tracking-tight">Filings</h1>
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
          Filings will be listed here with their company, type and progress. Uploading isn't
          available in this version yet.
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
            <tr key={filing.id} className="border-t border-line align-top">
              <td className="px-4 py-3 font-semibold">{filing.company_name ?? filing.filename}</td>
              <td className="px-4 py-3">{words(filing.event_type)}</td>
              <td className="px-4 py-3">
                {words(filing.status)}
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
