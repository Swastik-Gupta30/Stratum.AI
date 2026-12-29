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
