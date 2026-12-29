/** The statuses of a filing, in order. The codes are those in the `filings` table. */
export const statusNames = {
  QUEUED: 'Waiting to start',
  PARSING: 'Reading the PDF',
  EXTRACTING: 'Finding the terms',
  CHECKING: 'Checking the quotes',
  IN_REVIEW: 'Ready for review',
  SEARCHING: 'Searching again',
  FINALISING: 'Writing the report',
  COMPLETED: 'Completed',
  REJECTED: 'Rejected',
  FAILED: 'Failed',
}

export const readingSteps = ['QUEUED', 'PARSING', 'EXTRACTING', 'CHECKING']

export const isWorking = ({ status }) =>
  [...readingSteps, 'SEARCHING', 'FINALISING'].includes(status)

/** The filters of the filings page, in the order in which the list shows them. */
export const filters = {
  attention: ['Needs attention', ({ status }) => status === 'IN_REVIEW' || status === 'FAILED'],
  working: ['In progress', isWorking],
  completed: ['Completed', ({ status }) => status === 'COMPLETED'],
  rejected: ['Rejected', ({ status }) => status === 'REJECTED'],
}

/** When the last reading began and, once it was finished, ended. Older filings have no record. */
export function readingTime({ history }) {
  const events = history.toReversed() // oldest first
  const done = events.findIndex(({ action }) => action === 'READ')
  const start = events
    .slice(0, done < 0 ? undefined : done)
    .findLast(({ action }) => action === 'UPLOADED' || action === 'RETRIED')
  return { start: start?.at, end: events[done]?.at }
}

/** "1 min 5 s" */
export function duration(from, to) {
  const seconds = Math.max(0, Math.round((new Date(to) - new Date(from)) / 1000))
  const minutes = Math.floor(seconds / 60)
  return minutes ? `${minutes} min ${seconds % 60} s` : `${seconds} s`
}
