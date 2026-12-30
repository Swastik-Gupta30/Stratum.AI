import { useState } from 'react'
import { useRule } from '../../api'
import { Doubt } from '../filing/Ask'

/** What a SEBI rule means, and SEBI's own words. Loaded when someone opens it. */
export function RuleText({ id, title }) {
  const [open, setOpen] = useState(false)
  return (
    <div className="print:hidden">
      <button
        type="button"
        aria-expanded={open}
        onClick={() => setOpen(!open)}
        className="min-h-11 cursor-pointer text-sm underline underline-offset-4"
      >
        {open ? 'Hide the explanation' : 'Explain this rule'}
        <span className="sr-only">: {title}</span>
      </button>
      {open && <Explanation id={id} title={title} />}
    </div>
  )
}

function Explanation({ id, title }) {
  const { data, error } = useRule(id)
  if (error) return <p className="text-sm text-bad">{error.message}</p>
  if (!data) {
    return (
      <p role="status" className="text-sm text-muted">
        Reading SEBI's text…
      </p>
    )
  }
  return (
    <section
      aria-label={`Explanation: ${title}`}
      className="mb-2 space-y-4 rounded-lg bg-panel px-4 py-3 text-sm"
    >
      <div>
        <h3 className="font-semibold">In plain words</h3>
        {data.points.length > 0 && (
          <>
            <p className="text-muted">Written by AI. Every sentence is based on a quote.</p>
            <ul className="mt-2 space-y-3">
              {data.points.map((point) => (
                <li key={point.text}>
                  <span className="block text-base">{point.text}</span>
                  {point.doubt && <Doubt>{point.doubt}</Doubt>}
                  <span className="mt-1 block border-l-2 border-line pl-3 text-muted">
                    “{point.quote}” <Reference source={point} />
                  </span>
                </li>
              ))}
            </ul>
          </>
        )}
        {data.problem && <p className="mt-1">{data.problem}</p>}
      </div>
      <div>
        <h3 className="font-semibold">SEBI's text</h3>
        {data.sources.map((source) => (
          <blockquote key={source.reference} className="mt-2">
            {source.text} <Reference source={source} />
          </blockquote>
        ))}
        <p className="mt-2 text-muted">
          As amended to July 2026, without the marks of earlier amendments.
        </p>
      </div>
    </section>
  )
}

export const Reference = ({ source }) => (
  <a
    href={source.url}
    target="_blank"
    rel="noreferrer"
    className="whitespace-nowrap underline underline-offset-4"
  >
    Regulation {source.reference}
    <span className="sr-only"> (opens in a new tab)</span>
  </a>
)
