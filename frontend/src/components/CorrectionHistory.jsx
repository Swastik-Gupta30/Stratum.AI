export default function CorrectionHistory({ corrections }) {
  if (!corrections || corrections.length === 0) {
    return (
      <div style={{ marginTop: '24px' }}>
        <h3>Correction History</h3>
        <p style={{ color: 'var(--text-secondary)' }}>No corrections recorded yet.</p>
      </div>
    )
  }

  return (
    <div style={{ marginTop: '24px' }}>
      <h3>Correction History ({corrections.length})</h3>
      {corrections.map((corr, idx) => (
        <div key={idx} className="card" style={{ marginBottom: '12px' }}>
          <h4 style={{ marginBottom: '8px' }}>{corr.variable_key}</h4>
          
          <div style={{ display: 'flex', alignItems: 'center', marginBottom: '8px', fontFamily: 'var(--font-mono)' }}>
            <span style={{ textDecoration: 'line-through', color: 'var(--accent-red)' }}>
              {JSON.stringify(corr.original_value)}
            </span>
            <span style={{ margin: '0 8px' }}>→</span>
            <span style={{ color: 'var(--accent-green)' }}>
              {JSON.stringify(corr.corrected_value)}
            </span>
          </div>

          {corr.correction_reason && (
            <p style={{ fontStyle: 'italic', marginBottom: '8px', color: 'var(--text-secondary)' }}>
              "{corr.correction_reason}"
            </p>
          )}

          <div style={{ fontSize: '12px', color: 'var(--text-secondary)' }}>
            By: {corr.corrected_by} • {new Date(corr.created_at).toLocaleString()}
          </div>
        </div>
      ))}
    </div>
  )
}
