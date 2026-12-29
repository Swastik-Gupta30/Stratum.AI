import { format, when } from './value'

const show = (event, value, nothing) => (value === null ? nothing : format(event.kind, value))

const sentences = {
  UPLOADED: () => 'uploaded the filing',
  READ: () => 'read the filing',
  FAILED: () => "couldn't finish",
  RETRIED: () => 'tried again',
  CORRECTED: (event) =>
    `changed ${event.label} from ${show(event, event.old_value, 'no proven value')} to ${show(event, event.new_value, 'not stated')}`,
  SEARCHED: (event) => `sent an agent to search again for ${event.label}`,
  SEARCH_ENDED: (event) => `finished the search for ${event.label}`,
  NOTED: (event) => (event.new_value ? 'changed the notes' : 'removed the notes'),
  APPROVED: () => 'approved the filing',
  REJECTED: () => 'rejected the filing',
  REPORTED: () => 'wrote the report',
}

export function History({ events }) {
  if (events.length === 0) {
    return <p>Nothing yet. This filing was added before CAACE kept a history.</p>
  }
  return (
    <ol aria-label="History" className="divide-y divide-line rounded-lg border border-line">
      {events.map((event) => {
        const more = event.action === 'NOTED' ? event.new_value : event.reason
        return (
          <li key={event.id} className="px-4 py-3 wrap-anywhere">
            <p>
              <strong className="font-semibold">{event.by ?? 'CAACE'}</strong>{' '}
              {sentences[event.action](event)}
            </p>
            {more && <p className="mt-1 whitespace-pre-line">{more}</p>}
            <p className="mt-1 text-sm text-muted">
              <time dateTime={event.at}>{when(event.at)}</time>
            </p>
          </li>
        )
      })}
    </ol>
  )
}
