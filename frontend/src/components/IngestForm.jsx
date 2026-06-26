import { useState, useEffect } from 'react'
import { API } from '../constants'

export default function IngestForm() {
  const [file, setFile] = useState(null)
  const [ticker, setTicker] = useState('')
  const [companyName, setCompanyName] = useState('')
  const [isin, setIsin] = useState('')
  const [exchangeBroadcastId, setExchangeBroadcastId] = useState('')
  const [eventType, setEventType] = useState('')
  
  const [taskId, setTaskId] = useState(null)
  const [taskStatus, setTaskStatus] = useState(null)
  const [polling, setPolling] = useState(false)
  const [error, setError] = useState(null)
  const [eventTypes, setEventTypes] = useState([])

  useEffect(() => {
    fetch(API.configEventTypes())
      .then(res => res.json())
      .then(data => {
        setEventTypes(data.event_types)
        if (data.event_types.length > 0) setEventType(data.event_types[0])
      })
      .catch(console.error)
  }, [])

  useEffect(() => {
    let interval = null
    if (polling && taskId) {
      interval = setInterval(async () => {
        try {
          const res = await fetch(API.ingestStatus(taskId))
          const data = await res.json()
          setTaskStatus(data.status)
          if (data.status === 'SUCCESS' || data.status === 'FAILURE') {
            setPolling(false)
            clearInterval(interval)
          }
        } catch (err) {
          console.error(err)
        }
      }, 3000)
    }
    return () => {
      if (interval) clearInterval(interval)
    }
  }, [polling, taskId])

  function handleFileChange(e) {
    if (e.target.files && e.target.files[0]) {
      const selectedFile = e.target.files[0]
      if (!selectedFile.name.endsWith('.pdf')) {
        setError('Only PDF files are supported')
        setFile(null)
        return
      }
      setError(null)
      setFile(selectedFile)
    }
  }

  async function handleSubmit(e) {
    e.preventDefault()
    setError(null)
    setTaskStatus(null)

    if (!file) {
      setError('Please select a PDF file to upload')
      return
    }
    if (!ticker.trim()) {
      setError('Please enter a Ticker')
      return
    }
    
    try {
      const formData = new FormData()
      formData.append('exchange_broadcast_id', exchangeBroadcastId.trim() || 'BC-' + Math.floor(Math.random() * 1000000))
      formData.append('isin', isin.trim() || 'US' + Math.floor(Math.random() * 10000000000).toString().padStart(10, '0'))
      formData.append('ticker', ticker.trim().toUpperCase())
      formData.append('company_name', companyName.trim() || 'Auto Company')
      formData.append('event_type', eventType || 'BUYBACK')
      formData.append('file', file)

      const res = await fetch(`${API.ingest()}`, {
        method: 'POST',
        body: formData
      })

      if (!res.ok) {
        const errData = await res.json()
        let errMsg = 'Ingestion failed'
        if (Array.isArray(errData.detail)) {
          errMsg = errData.detail.map(d => `${(d.loc || []).join('.')}: ${d.msg}`).join(', ')
        } else if (typeof errData.detail === 'string') {
          errMsg = errData.detail
        }
        throw new Error(errMsg)
      }
      
      const data = await res.json()
      setTaskId(data.task_id)
      setPolling(true)
      setTaskStatus('PENDING')
      
      // Reset file input
      setFile(null)
      setTicker('')
      setCompanyName('')
      setIsin('')
      setExchangeBroadcastId('')
      e.target.reset()
    } catch (err) {
      setError(err.message)
    }
  }

  return (
    <div className="card">
      <h2>Ingest New Filing</h2>
      <form onSubmit={handleSubmit} style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '16px', marginTop: '16px' }}>
        
        <div>
          <label>Select Disclosure PDF</label>
          <input 
            type="file" 
            accept=".pdf"
            onChange={handleFileChange}
            style={{ width: '100%' }}
          />
        </div>

        <div>
          <label>Ticker *</label>
          <input 
            placeholder="e.g. RELIANCE"
            value={ticker}
            onChange={e => setTicker(e.target.value)}
            style={{ width: '100%', boxSizing: 'border-box' }}
          />
        </div>

        <div>
          <label style={{ display: 'block', marginBottom: '6px', fontWeight: 'bold' }}>Company Name (optional)</label>
          <input 
            placeholder="e.g. Infosys Ltd"
            value={companyName}
            onChange={e => setCompanyName(e.target.value)}
            style={{ width: '100%', boxSizing: 'border-box' }}
          />
        </div>

        <div>
          <label style={{ display: 'block', marginBottom: '6px', fontWeight: 'bold' }}>ISIN (optional)</label>
          <input 
            placeholder="e.g. INE009A01021"
            value={isin}
            onChange={e => setIsin(e.target.value)}
            style={{ width: '100%', boxSizing: 'border-box' }}
          />
        </div>

        <div>
          <label style={{ display: 'block', marginBottom: '6px', fontWeight: 'bold' }}>Exchange Broadcast ID (optional)</label>
          <input 
            placeholder="e.g. 123456"
            value={exchangeBroadcastId}
            onChange={e => setExchangeBroadcastId(e.target.value)}
            style={{ width: '100%', boxSizing: 'border-box' }}
          />
        </div>

        <div>
          <label style={{ display: 'block', marginBottom: '6px', fontWeight: 'bold' }}>Event Type</label>
          <select value={eventType} onChange={e => setEventType(e.target.value)} style={{ width: '100%' }}>
            {eventTypes.map(type => (
              <option key={type} value={type}>{type}</option>
            ))}
          </select>
        </div>

        <div style={{ gridColumn: 'span 2', display: 'flex', alignItems: 'center', gap: '16px', marginTop: '8px' }}>
          <button type="submit" disabled={polling} style={{ padding: '10px 24px' }}>
            Upload & Ingest
          </button>
          
          {taskStatus && (
            <span className="badge" style={{ backgroundColor: 'var(--accent-blue)', color: '#000', padding: '6px 12px' }}>
              Task Status: {taskStatus}
            </span>
          )}
        </div>
      </form>
      {error && <p style={{ color: 'var(--accent-red)', marginTop: '12px', fontWeight: 'bold' }}>{error}</p>}
    </div>
  )
}
