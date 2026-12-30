import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { isWorking } from './filingStatus'

const UNREACHABLE = "CAACE's server isn't responding."

/**
 * Errors have a message for the user and, if the server answered, its `status`. `fields` is set
 * when single inputs were refused, and `filingId` when an uploaded file is already stored.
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

  const { detail } = body ?? {}
  if (response.status === 422 && Array.isArray(detail)) {
    const fields = Object.fromEntries(
      detail.map(({ loc, type, msg }) => [
        loc.at(-1),
        { missing: type === 'missing', message: msg.replace(/^Value error, /, '') },
      ]),
    )
    throw failure('Some values are missing or wrong.', { status: 422, fields })
  }
  const message = detail?.message ?? (typeof detail === 'string' ? detail : UNREACHABLE)
  throw failure(message, { status: response.status, filingId: detail?.filing_id })
}

const failure = (message, details) => Object.assign(new Error(message), details)

const send = (method, path, body) =>
  request(path, {
    method,
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })

/** { user: { username, name, role } | null, accounts_exist } */
export const useSession = () =>
  useQuery({
    queryKey: ['session'],
    queryFn: ({ signal }) => request('/session', { signal }),
    staleTime: Infinity, // main.jsx changes it when the server says that nobody is signed in
  })

export function useSignIn() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (given) => send('POST', '/session', given),
    onSuccess: (session) => client.setQueryData(['session'], session),
  })
}

export function useSignOut() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: () => request('/session', { method: 'DELETE' }),
    onSuccess: (session) => {
      client.setQueryData(['session'], session)
      for (const key of ['filings', 'outcome', 'lessons']) client.removeQueries({ queryKey: [key] })
    },
  })
}

const ranks = ['VIEWER', 'ANALYST', 'APPROVER']

/** Whether the signed-in user has this role or a higher one. The server checks it again. */
export function useMay(role) {
  const user = useSession().data?.user
  return !!user && ranks.indexOf(user.role) >= ranks.indexOf(role)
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

const isAnswering = ({ questions, audits }) =>
  [...questions, ...audits].some(({ points, error }) => points === null && error === null)

/** The fields of `FilingDetails` in backend/caace/api.py. */
export const useFiling = (id) =>
  useQuery({
    queryKey: ['filings', id],
    queryFn: ({ signal }) => request(`/filings/${id}`, { signal }),
    refetchInterval: ({ state }) => state.data && (isWorking(state.data) || isAnswering(state.data)) && 1000,
  })

/** Takes { file, type } and returns { id }. Without a type, the server looks at the file. */
export function useUpload() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: async ({ file, type }) => {
      const body = new FormData()
      body.append('file', await file) // a File, or the promise of one
      body.append('event_type', type)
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

/**
 * Changes a filing: { method, path, body }. The server answers with the whole changed filing.
 * After a refusal the latest state is loaded, because someone else may have changed it.
 */
export function useChange(id) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: ({ method, path, body }) => send(method, `/filings/${id}${path}`, body),
    onSuccess: (filing) => {
      client.setQueryData(['filings', id], filing)
      return client.invalidateQueries({ queryKey: ['filings'], exact: true })
    },
    onError: () => client.invalidateQueries({ queryKey: ['filings', id] }),
  })
}

/** The fields of `ReviewOutcome` in backend/caace/review.py, for this version of the filing. */
export const useOutcome = (filing, investor) =>
  useQuery({
    queryKey: ['outcome', filing?.id, filing?.version, investor],
    queryFn: () => send('POST', `/filings/${filing.id}/outcome`, investor),
    enabled: !!filing?.groups.length,
    placeholderData: keepPreviousData,
  })

/** The fields of `Lesson` in backend/caace/memory.py. */
export const useLessons = () =>
  useQuery({ queryKey: ['lessons'], queryFn: ({ signal }) => request('/lessons', { signal }) })

export function useForget() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (id) => request(`/lessons/${id}`, { method: 'DELETE' }),
    onSuccess: (lessons) => client.setQueryData(['lessons'], lessons),
    onError: () => client.invalidateQueries({ queryKey: ['lessons'] }),
  })
}

/** The fields of `Explanation` in backend/caace/regulations.py. */
export const useRule = (id) =>
  useQuery({
    queryKey: ['rules', id],
    queryFn: ({ signal }) => request(`/rules/${id}`, { signal }),
    // The law doesn't change while someone reads. An answer that is missing is worth another try.
    staleTime: ({ state }) => (state.data?.points.length ? Infinity : 0),
  })

export const reportFile = (id, type) => `/api/filings/${id}/report.${type}`
export const pageImage = (id, number) => `/api/filings/${id}/pages/${number}`

/** The fields of `Accuracy` in backend/caace/accuracy.py. */
export const useAccuracy = () =>
  useQuery({ queryKey: ['accuracy'], queryFn: ({ signal }) => request('/accuracy', { signal }) })

/** Takes `BuybackInput` and returns `BuybackResult`, both in backend/caace/buyback.py. */
export const useBuyback = (input) =>
  useQuery({
    queryKey: ['buyback', input],
    queryFn: () => send('POST', '/calculator/buyback', input),
    placeholderData: keepPreviousData,
  })
