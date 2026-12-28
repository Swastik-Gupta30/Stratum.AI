import { useQuery } from '@tanstack/react-query'

const UNREACHABLE = "CAACE's server isn't responding."

async function get(path, signal) {
  let response
  try {
    response = await fetch(`/api${path}`, { signal })
  } catch {
    throw new Error(UNREACHABLE)
  }
  const body = await response.json().catch(() => null)
  if (!response.ok || body === null) {
    throw new Error(typeof body?.detail === 'string' ? body.detail : UNREACHABLE)
  }
  return body
}

/** { ok, services: [{ id: 'database' | 'worker' | 'ai', ok, message }] } */
export const useStatus = () =>
  useQuery({
    queryKey: ['status'],
    queryFn: ({ signal }) => get('/status', signal),
    refetchInterval: 10_000,
  })

/** The fields of `Filing` in backend/caace/api.py. */
export const useFilings = () =>
  useQuery({
    queryKey: ['filings'],
    queryFn: ({ signal }) => get('/filings', signal),
  })
