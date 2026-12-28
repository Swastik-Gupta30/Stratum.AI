import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { isWorking } from './filingStatus'

const UNREACHABLE = "CAACE's server isn't responding."

/**
 * Errors have a message for the user. `fields` is set when single inputs were refused, and
 * `filingId` when an uploaded file is already stored.
 */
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
  if (body?.detail?.message) {
    throw Object.assign(new Error(body.detail.message), { filingId: body.detail.filing_id })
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
    refetchInterval: ({ state }) => state.data?.some(isWorking) && 2000,
  })

/** The fields of `FilingDetails` in backend/caace/api.py. */
export const useFiling = (id) =>
  useQuery({
    queryKey: ['filings', id],
    queryFn: ({ signal }) => request(`/filings/${id}`, { signal }),
    refetchInterval: ({ state }) => state.data && isWorking(state.data) && 2000,
  })

/** Takes a File and returns { id }. */
export function useUpload() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (file) => {
      const body = new FormData()
      body.append('file', file)
      return request('/filings', { method: 'POST', body })
    },
    onSuccess: () => client.invalidateQueries({ queryKey: ['filings'] }),
  })
}

export function useRetry(id) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: () => request(`/filings/${id}/retry`, { method: 'POST' }),
    onSettled: () => client.invalidateQueries({ queryKey: ['filings'] }),
  })
}

export const pageImage = (id, number) => `/api/filings/${id}/pages/${number}`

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
