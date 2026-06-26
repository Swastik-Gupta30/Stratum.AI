import { useState } from 'react'
import ProcessingQueue from './components/ProcessingQueue'
import ReviewPanel from './components/ReviewPanel'
import IngestForm from './components/IngestForm'

export default function App() {
  const [selectedEventId, setSelectedEventId] = useState(null)
  const [view, setView] = useState('queue')

  function handleSelectEvent(eventId) {
    setSelectedEventId(eventId)
    setView('review')
  }

  function handleBack() {
    setSelectedEventId(null)
    setView('queue')
  }

  return (
    <div style={{ minHeight: '100vh', padding: '20px' }}>
      <nav style={{ marginBottom: '20px', borderBottom: '1px solid var(--border-color)', paddingBottom: '10px' }}>
        <h1 style={{ display: 'inline-block', marginRight: '20px' }}>CAACE Dashboard</h1>
        {view === 'review' && (
          <button onClick={handleBack}>← Back to Queue</button>
        )}
      </nav>
      {view === 'queue' && (
        <>
          <IngestForm />
          <ProcessingQueue onSelectEvent={handleSelectEvent} />
        </>
      )}
      {view === 'review' && selectedEventId && (
        <ReviewPanel eventId={selectedEventId} onBack={handleBack} />
      )}
    </div>
  )
}
