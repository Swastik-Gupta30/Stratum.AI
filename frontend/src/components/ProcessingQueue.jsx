import { useState, useEffect } from 'react'
import { API, STATUS_COLORS } from '../constants'

export default function ProcessingQueue({ onSelectEvent }) {
  const [events, setEvents] = useState([])
  const [total, setTotal] = useState(0)
  const [page, setPage] = useState(1)
  const [statusFilter, setStatusFilter] = useState('')
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    let active = true
    const fetchEvents = async () => {
      try {
        const url = `${API.events()}?page=${page}&page_size=20${statusFilter ? `&status_filter=${statusFilter}` : ''}`
        const res = await fetch(url)
        if (!res.ok) throw new Error('Failed to fetch events')
        const data = await res.json()
        if (active) {
          setEvents(data.events)
          setTotal(data.total)
          setLoading(false)
        }
      } catch (err) {
        console.error(err)
        if (active) setLoading(false)
      }
    }

    fetchEvents()
    const interval = setInterval(fetchEvents, 10000)
    return () => {
      active = false
      clearInterval(interval)
    }
  }, [page, statusFilter])

  return (
    <div className="card">
      <h2>Processing Queue</h2>
      <div style={{ margin: '16px 0' }}>
        <label style={{ marginRight: '8px' }}>Filter by Status:</label>
        <select value={statusFilter} onChange={e => { setStatusFilter(e.target.value); setPage(1); }}>
          <option value="">All</option>
          {Object.keys(STATUS_COLORS).map(status => (
            <option key={status} value={status}>{status}</option>
          ))}
        </select>
      </div>

      {loading ? (
        <p>Loading...</p>
      ) : (
        <>
          <table>
            <thead>
              <tr>
                <th>Ticker</th>
                <th>Company</th>
                <th>Type</th>
                <th>Status</th>
                <th>Updated</th>
                <th>Action</th>
              </tr>
            </thead>
            <tbody>
              {events.map(event => (
                <tr key={event.event_id}>
                  <td>{event.ticker}</td>
                  <td>{event.company_name}</td>
                  <td>{event.event_type}</td>
                  <td>
                    <span className="badge" style={{ backgroundColor: STATUS_COLORS[event.processing_status] || 'var(--text-secondary)' }}>
                      {event.processing_status}
                    </span>
                  </td>
                  <td>{new Date(event.updated_at).toLocaleString()}</td>
                  <td>
                    {event.processing_status === 'HUMAN_REVIEW' ? (
                      <button style={{ backgroundColor: 'var(--accent-yellow)', color: '#000' }} onClick={() => onSelectEvent(event.event_id)}>
                        Review →
                      </button>
                    ) : (
                      <button onClick={() => onSelectEvent(event.event_id)}>
                        View
                      </button>
                    )}
                  </td>
                </tr>
              ))}
              {events.length === 0 && (
                <tr><td colSpan="6" style={{ textAlign: 'center' }}>No events found.</td></tr>
              )}
            </tbody>
          </table>
          <div style={{ marginTop: '16px', display: 'flex', justifyContent: 'space-between' }}>
            <button disabled={page === 1} onClick={() => setPage(p => p - 1)}>Prev</button>
            <span>Page {page} ({total} total)</span>
            <button disabled={page * 20 >= total} onClick={() => setPage(p => p + 1)}>Next</button>
          </div>
        </>
      )}
    </div>
  )
}
