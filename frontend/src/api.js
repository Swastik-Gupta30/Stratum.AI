import { keepPreviousData, useQuery } from '@tanstack/react-query'

const UNREACHABLE = "CAACE's server isn't responding."

/** Errors have a message for the user. `fields` is set when single inputs were refused. */
async function request(path, options) {
  let response
  try {
    response = await fetch(`/api${path}`, options)
  } catch {
    throw new Error(UNREACHABLE)
  }
  const body = await response.json().catch(() => null)
  if (response.ok && body !== null) return body

  if (response.status === 422 && Array.isArray(body?.detail)) {
    const error = new Error('Some values are missing or wrong.')
    error.fields = Object.fromEntries(
      body.detail.map(({ loc, type, msg }) => [
        loc.at(-1),
        { missing: type === 'missing', message: msg.replace(/^Value error, /, '') },
      ]),
    )
    throw error
  }
  throw new Error(typeof body?.detail === 'string' ? body.detail : UNREACHABLE)
}

/** { ok, services: [{ id: 'database' | 'worker' | 'ai', ok, message }] } */
export const useStatus = () =>
  useQuery({
    queryKey: ['status'],
    queryFn: ({ signal }) => request('/status', { signal }),
    refetchInterval: 10_000,
  })

/** The fields of `Filing` in backend/caace/api.py. */
export const useFilings = () =>
  useQuery({
    queryKey: ['filings'],
    queryFn: ({ signal }) => request('/filings', { signal }),
  })

/** Takes `BuybackInput` and returns `BuybackResult`, both in backend/caace/buyback.py. */
export const useBuyback = (input) =>
  useQuery({
    queryKey: ['buyback', input],
    queryFn: ({ signal }) =>
      request('/calculator/buyback', {
        signal,
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(input),
      }),
    placeholderData: keepPreviousData,
    retry: (failures, error) => !error.fields && failures < 1,
  })
