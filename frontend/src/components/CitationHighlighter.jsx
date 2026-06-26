export default function CitationHighlighter({ text, offsetStart, offsetEnd }) {
  if (!text || offsetStart === undefined || offsetEnd === undefined || offsetStart === offsetEnd) {
    return <p style={{ color: 'var(--text-secondary)' }}>No citation text available for this variable.</p>
  }

  const before = text.slice(0, offsetStart)
  const highlighted = text.slice(offsetStart, offsetEnd)
  const after = text.slice(offsetEnd)

  return (
    <div style={{ fontFamily: 'var(--font-mono)', lineHeight: 1.6, whiteSpace: 'pre-wrap', backgroundColor: 'var(--bg-secondary)', padding: '16px', borderRadius: '4px' }}>
      <span>{before}</span>
      <mark style={{ background: 'var(--accent-yellow)', color: '#000', borderRadius: '2px', padding: '0 2px' }}>
        {highlighted}
      </mark>
      <span>{after}</span>
    </div>
  )
}
