import { useStatus } from '../api'
import { LoadError } from '../components/LoadError'
import { StatusMark } from '../components/StatusMark'
import { serviceNames } from '../serviceNames'

export function SystemStatus() {
  const { data, error, refetch } = useStatus()
  return (
    <>
      <title>System status · CAACE</title>
      <h1 className="mb-6 text-3xl font-bold tracking-tight">System status</h1>
      {error ? (
        <LoadError error={error} onRetry={() => refetch()} />
      ) : !data ? (
        <p role="status" className="text-muted">Checking…</p>
      ) : (
        <>
          <ul className="divide-y divide-line rounded-lg border border-line">
            {data.services.map((service) => (
              <li key={service.id} className="flex gap-3 px-5 py-4">
                <StatusMark ok={service.ok} />
                <div className="min-w-0">
                  <p className="font-semibold">{serviceNames[service.id]}</p>
                  <p className="wrap-anywhere text-muted">{service.message}</p>
                </div>
              </li>
            ))}
          </ul>
          <p className="mt-3 text-sm text-muted">Updates by itself every 10 seconds.</p>
        </>
      )}
    </>
  )
}
