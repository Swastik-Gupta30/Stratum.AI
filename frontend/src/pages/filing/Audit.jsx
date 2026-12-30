import { useChange, useMay } from '../../api'
import { button } from '../../components/looks'
import { Spinner } from '../../components/StatusMark'
import { Reference } from '../calculator/RuleText'
import { Doubt, isOpen, Points, Steps } from './Ask'

/** What the auditor found about a check that isn't a pass, or the button that sends it. */
export function Audit({ filing, check, selected, onSelect }) {
  const mayAsk = useMay('ANALYST') && filing.status === 'IN_REVIEW'
  const audit = filing.audits.find(({ rule }) => rule === check.id)
  if (!check.explainable) return null
  if (!audit) return mayAsk && <Send filing={filing} check={check} />
  return (
    <section
      aria-label={`Auditor: ${check.title}`}
      className="mt-3 rounded-lg border border-line bg-panel px-4 py-3"
    >
      <h3 className="font-semibold">What the auditor found</h3>
      {isOpen(audit) ? (
        <div role="status">
          <p className="mt-1 flex items-center gap-2">
            <Spinner />
            {audit.steps.length === 0 ? 'Waiting for the auditor…' : 'Looking for an explanation…'}
          </p>
          <Steps steps={audit.steps} />
        </div>
      ) : audit.error ? (
        <>
          <p className="mt-1">The auditor couldn't finish. {audit.error}</p>
          {mayAsk && <Send filing={filing} check={check} again />}
        </>
      ) : (
        <Found audit={audit} selected={selected} onSelect={onSelect} />
      )}
    </section>
  )
}

function Found({ audit, selected, onSelect }) {
  const inFiling = audit.points.filter(({ page }) => page !== null)
  const inRule = audit.points.filter(({ page }) => page === null)
  const { left_out: leftOut } = audit
  return (
    <>
      <p className="text-sm text-muted">
        Written by AI, each sentence with its quote. It can't change the result.
      </p>
      {inFiling.length > 0 ? (
        <div className="mt-2 rounded-lg bg-page">
          <Points points={inFiling} selected={selected} onSelect={onSelect} />
        </div>
      ) : (
        <p className="mt-2">It found nothing in the filing that explains this.</p>
      )}
      {inRule.length > 0 && (
        <>
          <h4 className="mt-3 text-sm font-semibold">From SEBI's text</h4>
          <ul className="mt-1 space-y-3">
            {inRule.map((point) => (
              <li key={point.text}>
                <span className="block">{point.text}</span>
                {point.doubt && <Doubt>{point.doubt}</Doubt>}
                <span className="mt-1 block border-l-2 border-line pl-3 text-sm text-muted">
                  “{point.quote}” <Reference source={point} />
                </span>
              </li>
            ))}
          </ul>
        </>
      )}
      {leftOut > 0 && (
        <p className="mt-2 text-sm">
          {leftOut === 1 ? '1 statement was' : `${leftOut} statements were`} left out, because no
          quote proves {leftOut === 1 ? 'it' : 'them'}.
        </p>
      )}
      <details className="mt-1 text-sm">
        <summary className="inline-flex min-h-11 cursor-pointer items-center underline underline-offset-4">
          How the auditor got there
        </summary>
        <Steps steps={audit.steps} />
      </details>
    </>
  )
}

function Send({ filing, check, again = false }) {
  const change = useChange(filing.id)
  return (
    <div className="mt-2">
      <button
        type="button"
        disabled={change.isPending || filing.audits.some(isOpen)}
        onClick={() => change.mutate({ method: 'POST', path: `/checks/${check.id}/audit` })}
        className={button.plain}
      >
        {again ? 'Try again' : 'Ask the auditor'}
        <span className="sr-only">: {check.title}</span>
      </button>
      {change.error && (
        <p role="alert" className="mt-2 text-bad">
          {change.error.message}
        </p>
      )}
    </div>
  )
}
