import { useState } from 'react'
import { API } from '../constants'

export default function ApprovalActions({ eventId, editedValues, onActionComplete }) {
  const [commentary, setCommentary] = useState('')
  const [analystId, setAnalystId] = useState('')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState(null)

  async function handleAction(action) {
    if (!analystId.trim()) {
      setError("Please enter your analyst ID")
      return
    }
    setLoading(true)
    setError(null)

    const body = {
      action,
      commentary,
      analyst_id: analystId,
      override_variables: action === 'OVERRIDE' ? editedValues : {}
    }

    try {
      const res = await fetch(API.eventApprove(eventId), {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body)
      })

      if (!res.ok) {
        const err = await res.json()
        setError(err.detail || 'Action failed')
        setLoading(false)
        return
      }

      setLoading(false)
      onActionComplete(action)
    } catch (err) {
      setError(err.message || 'Action failed')
      setLoading(false)
    }
  }

  return (
    <div style={{ marginTop: '24px', padding: '16px', borderTop: '1px solid var(--border-color)' }}>
      <h3>Analyst Decision</h3>
      
      <div style={{ marginBottom: '12px', marginTop: '12px' }}>
        <input 
          style={{ width: '100%', boxSizing: 'border-box' }}
          placeholder="Your name / analyst ID" 
          value={analystId} 
          onChange={e => setAnalystId(e.target.value)} 
        />
      </div>
      
      <div style={{ marginBottom: '16px' }}>
        <textarea 
          style={{ width: '100%', boxSizing: 'border-box', minHeight: '80px' }}
          placeholder="Review notes..." 
          value={commentary} 
          onChange={e => setCommentary(e.target.value)} 
        />
      </div>

      <div style={{ display: 'flex', gap: '12px' }}>
        <button 
          style={{ backgroundColor: 'var(--accent-green)', flex: 1, color: '#000', fontWeight: 'bold' }} 
          disabled={loading} 
          onClick={() => handleAction('APPROVE')}
        >
          {loading ? 'Processing...' : 'APPROVE'}
        </button>
        
        <button 
          style={{ backgroundColor: 'var(--accent-yellow)', flex: 1, color: '#000', fontWeight: 'bold' }} 
          disabled={loading || Object.keys(editedValues).length === 0} 
          title={Object.keys(editedValues).length === 0 ? "Edit at least one variable to override" : ""}
          onClick={() => handleAction('OVERRIDE')}
        >
          {loading ? 'Processing...' : 'OVERRIDE'}
        </button>
        
        <button 
          style={{ backgroundColor: 'var(--accent-red)', flex: 1, color: '#000', fontWeight: 'bold' }} 
          disabled={loading} 
          onClick={() => {
            if (window.confirm('Mark this event as FAILED?')) {
              handleAction('REJECT')
            }
          }}
        >
          {loading ? 'Processing...' : 'REJECT'}
        </button>
      </div>

      {error && <p style={{ color: 'var(--accent-red)', marginTop: '12px' }}>{error}</p>}
    </div>
  )
}
