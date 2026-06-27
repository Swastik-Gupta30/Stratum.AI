import { useState, useEffect } from 'react'
import { API, STATUS_COLORS, FLAG_COLORS } from '../constants'
import CitationHighlighter from './CitationHighlighter'
import ApprovalActions from './ApprovalActions'
import CorrectionHistory from './CorrectionHistory'
import { useWebSocket } from '../hooks/useWebSocket'

export default function ReviewPanel({ eventId, onBack }) {
  const [reviewData, setReviewData] = useState(null)
  const [selectedVariable, setSelectedVariable] = useState(null)
  const [editedValues, setEditedValues] = useState({})
  const [loading, setLoading] = useState(true)
  const [wsStatus, setWsStatus] = useState(null)
  const [error, setError] = useState(null)

  useEffect(() => {
    fetch(API.eventReview(eventId))
      .then(res => {
        if (!res.ok) throw new Error('Failed to fetch review data')
        return res.json()
      })
      .then(data => {
        setReviewData(data)
        setLoading(false)
      })
      .catch(err => {
        console.error(err)
        setError(err.message)
        setLoading(false)
      })
  }, [eventId])

  useWebSocket(eventId, (msg) => {
    if (msg.status) {
      setWsStatus(msg.status)
    }
  })

  function handleActionComplete(action) {
    if (action === 'APPROVE' || action === 'REJECT') {
      onBack()
    } else if (action === 'OVERRIDE') {
      setLoading(true)
      setEditedValues({})
      // Refetch
      fetch(API.eventReview(eventId))
        .then(res => res.json())
        .then(data => {
          setReviewData(data)
          setLoading(false)
        })
    }
  }

  if (loading) return <div>Loading review data...</div>
  if (error) return <div style={{ color: 'var(--accent-red)' }}>Error: {error}</div>
  if (!reviewData) return null

  const currentStatus = wsStatus || reviewData.metadata.processing_status

  return (
    <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '20px' }}>
      
      {/* LEFT COLUMN */}
      <div>
        <div className="card">
          <h2>Event Metadata</h2>
          <div style={{ marginBottom: '16px' }}>
            <span className="badge" style={{ backgroundColor: STATUS_COLORS[currentStatus] || 'var(--text-secondary)' }}>
              {currentStatus}
            </span>
          </div>
          <div style={{ display: 'grid', gridTemplateColumns: 'auto 1fr', gap: '8px', fontSize: '14px' }}>
            {Object.entries(reviewData.metadata || {}).map(([key, value]) => (
              <React.Fragment key={key}>
                <strong style={{ color: 'var(--text-secondary)' }}>{key}:</strong>
                <span style={{ wordBreak: 'break-all' }}>{String(value)}</span>
              </React.Fragment>
            ))}
          </div>
        </div>

        {reviewData.synthesis_output && Object.keys(reviewData.synthesis_output).length > 0 && (
          <div className="card">
            <h2>AI Synthesis Report</h2>
            
            <div style={{ marginBottom: '16px' }}>
              <h3 style={{ fontSize: '14px', color: 'var(--text-secondary)', marginBottom: '8px' }}>Executive Summary</h3>
              <p style={{ fontSize: '14px', lineHeight: '1.5' }}>{reviewData.synthesis_output.executive_summary}</p>
            </div>

            <div style={{ marginBottom: '16px' }}>
              <h3 style={{ fontSize: '14px', color: 'var(--text-secondary)', marginBottom: '8px' }}>Arbitrage Assessment</h3>
              <p style={{ fontSize: '14px', lineHeight: '1.5' }}>{reviewData.synthesis_output.arbitrage_assessment}</p>
            </div>

            {reviewData.synthesis_output.analyst_attention_items?.length > 0 && (
              <div style={{ marginBottom: '16px' }}>
                <h3 style={{ fontSize: '14px', color: 'var(--accent-yellow)', marginBottom: '8px' }}>Attention Required</h3>
                <ul style={{ margin: 0, paddingLeft: '20px', fontSize: '14px' }}>
                  {reviewData.synthesis_output.analyst_attention_items.map((item, i) => (
                    <li key={i} style={{ marginBottom: '4px' }}>{item}</li>
                  ))}
                </ul>
              </div>
            )}
            
            <div style={{ marginBottom: '8px' }}>
              <h3 style={{ fontSize: '14px', color: 'var(--text-secondary)', marginBottom: '8px' }}>Compliance Summary</h3>
              <p style={{ fontSize: '14px', lineHeight: '1.5' }}>{reviewData.synthesis_output.compliance_summary}</p>
            </div>
          </div>
        )}

        <div className="card">
          <h2>Extracted Variables ({reviewData.extracted_variables?.length || 0})</h2>
          {reviewData.extracted_variables?.map(vari => {
            const isEdited = editedValues.hasOwnProperty(vari.variable_key)
            const valToDisplay = isEdited ? editedValues[vari.variable_key] : vari.extracted_value
            const conf = vari.extraction_confidence || 0
            let confColor = 'var(--accent-red)'
            if (conf >= 0.9) confColor = 'var(--accent-green)'
            else if (conf >= 0.7) confColor = 'var(--accent-yellow)'
            
            return (
              <div 
                key={vari.variable_key} 
                style={{ 
                  border: '1px solid var(--border-color)', 
                  padding: '12px', 
                  marginBottom: '12px', 
                  borderRadius: '4px',
                  cursor: 'pointer',
                  backgroundColor: selectedVariable?.variable_key === vari.variable_key ? 'var(--bg-secondary)' : 'transparent'
                }}
                onClick={() => setSelectedVariable(vari)}
              >
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                  <strong>{vari.variable_key}</strong>
                  {vari.verified_by_human && <span className="badge" style={{ backgroundColor: 'var(--accent-blue)', color: '#000' }}>Verified</span>}
                </div>
                
                <div style={{ margin: '8px 0' }}>
                  {isEdited ? (
                    <input 
                      value={valToDisplay} 
                      onChange={e => setEditedValues({ ...editedValues, [vari.variable_key]: e.target.value })}
                      onClick={e => e.stopPropagation()}
                    />
                  ) : (
                    <div style={{ display: 'flex', gap: '12px', alignItems: 'center' }}>
                      <span style={{ fontFamily: 'var(--font-mono)' }}>{String(valToDisplay)}</span>
                      <button style={{ padding: '2px 8px', fontSize: '12px' }} onClick={(e) => {
                        e.stopPropagation()
                        setEditedValues({ ...editedValues, [vari.variable_key]: vari.extracted_value })
                      }}>Edit</button>
                    </div>
                  )}
                </div>
                
                <div style={{ display: 'flex', alignItems: 'center', gap: '8px', fontSize: '12px' }}>
                  <div style={{ width: '100px', height: '4px', backgroundColor: 'var(--border-color)', borderRadius: '2px' }}>
                    <div style={{ width: `${Math.max(0, Math.min(100, conf * 100))}%`, height: '100%', backgroundColor: confColor, borderRadius: '2px' }}></div>
                  </div>
                  <span>{(conf * 100).toFixed(0)}% Conf</span>
                </div>
              </div>
            )
          })}
        </div>

        <div className="card">
          <h2>Calculation Results</h2>
          {Object.keys(reviewData.math_results || {}).length === 0 ? (
            <p style={{ color: 'var(--text-secondary)' }}>No calculations available.</p>
          ) : (
            <div style={{ display: 'flex', flexDirection: 'column', gap: '8px' }}>
              {Object.entries(reviewData.math_results || {}).map(([key, value]) => {
                if (key === 'status') return null
                const isYieldField = key.toLowerCase().includes('yield') || key.toLowerCase().includes('percent')
                let color = 'inherit'
                if (isYieldField) {
                  const num = parseFloat(value)
                  if (!isNaN(num)) color = num > 0 ? 'var(--accent-green)' : 'var(--accent-red)'
                }
                return (
                  <div key={key} style={{ display: 'flex', justifyContent: 'space-between', borderBottom: '1px solid var(--border-color)', paddingBottom: '4px' }}>
                    <span style={{ color: 'var(--text-secondary)' }}>{key}</span>
                    <span style={{ fontFamily: 'var(--font-mono)', fontWeight: 'bold', color }}>{String(value)}</span>
                  </div>
                )
              })}
            </div>
          )}
        </div>

        <div className="card">
          <h2>Compliance Flags ({reviewData.compliance_flags?.length || 0})</h2>
          {reviewData.compliance_flags?.map((flag, idx) => (
            <div key={idx} style={{ 
              borderLeft: `3px solid ${FLAG_COLORS[flag.severity] || 'var(--text-secondary)'}`, 
              paddingLeft: '12px',
              marginBottom: '16px'
            }}>
              <div style={{ display: 'flex', gap: '8px', alignItems: 'center', marginBottom: '4px' }}>
                <span className="badge" style={{ backgroundColor: FLAG_COLORS[flag.severity] || 'var(--text-secondary)', color: '#000' }}>
                  {flag.severity}
                </span>
                <strong>{flag.rule_key}</strong>
              </div>
              <p style={{ fontSize: '14px', marginBottom: '4px' }}>{flag.message}</p>
              <small style={{ color: 'var(--text-secondary)' }}>Variable: {flag.affected_variable}</small>
            </div>
          ))}
          {(!reviewData.compliance_flags || reviewData.compliance_flags.length === 0) && (
            <p style={{ color: 'var(--text-secondary)' }}>No compliance flags raised.</p>
          )}
        </div>

        <CorrectionHistory corrections={reviewData.correction_history} />

        <ApprovalActions 
          eventId={eventId} 
          editedValues={editedValues} 
          onActionComplete={handleActionComplete} 
        />
      </div>

      {/* RIGHT COLUMN */}
      <div>
        <div className="card" style={{ position: 'sticky', top: '20px' }}>
          <h2>Source Document</h2>
          
          {!selectedVariable ? (
            <div style={{ margin: '40px 0', textAlign: 'center', color: 'var(--text-secondary)' }}>
              <p>← Click a variable to highlight its source</p>
            </div>
          ) : (
            <div>
              <h3 style={{ marginBottom: '8px', color: 'var(--accent-blue)' }}>{selectedVariable.variable_key}</h3>
              <p style={{ fontSize: '12px', color: 'var(--text-secondary)', marginBottom: '16px' }}>
                Offset: {selectedVariable.char_offset_start} to {selectedVariable.char_offset_end}
              </p>
              
              <CitationHighlighter 
                text={reviewData.raw_markdown || selectedVariable.citation_source_text} 
                offsetStart={selectedVariable.char_offset_start}
                offsetEnd={selectedVariable.char_offset_end}
              />
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
import React from 'react'
