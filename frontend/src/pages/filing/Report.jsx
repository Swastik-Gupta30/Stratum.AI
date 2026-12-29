import { reportFile } from '../../api'
import { button } from '../../components/looks'
import { eventTypes } from '../../eventTypes'
import { Checks } from '../calculator/Details'
import { date, percent, rupees, whole } from '../calculator/format'
import { NoResult } from './Outcome'
import { ResultAnswer, ResultDetails } from './Result'
import { TermStatus } from './Terms'
import { display, when } from './value'

export function Report({ filing: { id, event_type: type, report } }) {
  const { investor: fields } = eventTypes[type]
  const terms = report.groups.flatMap((group) => group.terms)
  const { result, problems, checks, investor } = report.outcome
  return (
    <article aria-label="Report" className="space-y-10">
      <div className="flex flex-wrap gap-3 print:hidden">
        <a href={reportFile(id, 'pdf')} download className={`${button.main} inline-flex items-center`}>
          Download PDF
        </a>
        <a
          href={reportFile(id, 'json')}
          download
          className={`${button.plain} inline-flex items-center`}
        >
          Download JSON
        </a>
        <button type="button" onClick={() => window.print()} className={button.plain}>
          Print
        </button>
      </div>
      <section>
        <h2 className="mb-2 text-lg font-bold">Summary</h2>
        <p className="text-lg leading-relaxed wrap-anywhere">
          <Filled text={report.summary} terms={terms} />
        </p>
        <p className="mt-2 text-sm text-muted">
          {report.summary_note
            ? `Put together by code, not by AI. ${report.summary_note}`
            : 'Worded by AI. Every number and date in it was put in by code, from the approved terms below.'}
        </p>
      </section>

      {report.notes && (
        <section>
          <h2 className="mb-2 text-lg font-bold">Notes</h2>
          <p className="whitespace-pre-line wrap-anywhere">{report.notes}</p>
        </section>
      )}

      <section>
        <h2 className="mb-3 text-lg font-bold">Approved terms</h2>
        <table className="w-full text-left">
          <tbody>
            {terms.map((term) => (
              <tr key={term.name} className="border-t border-line align-top last:border-b">
                <th scope="row" className="py-2.5 pr-4 font-normal text-muted">
                  {term.label}
                </th>
                <td
                  // A long name may break anywhere. A number may not.
                  className={`py-2.5 pr-4 font-semibold ${term.kind === 'name' ? 'wrap-anywhere' : ''}`}
                >
                  {display(term) ?? 'Not stated'}
                  {term.correction && (
                    <span className="block text-sm font-normal wrap-anywhere">
                      {term.correction.by}: {term.correction.reason}
                    </span>
                  )}
                </td>
                <td className="py-2.5 text-sm">
                  <TermStatus status={term.status} />
                  {term.page && <span className="text-muted">Page {term.page}</span>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>

      <section>
        <h2 className="mb-3 text-lg font-bold">Outcome for an example investor</h2>
        <Investor investor={investor} fields={fields} />
        <div className="mt-4 rounded-lg bg-navy px-5 py-4 text-white">
          {result ? <ResultAnswer result={result} /> : <NoResult problems={problems} fields={fields} />}
        </div>
      </section>
      {result ? <ResultDetails result={result} /> : <Checks checks={checks} />}

      <p className="border-t border-line pt-4">
        Approved by <strong>{report.approved_by}</strong> on{' '}
        <time dateTime={report.approved_at}>{when(report.approved_at)}</time>.
      </p>
    </article>
  )
}

/** Puts the approved values where the summary has codes such as [offer_price]. */
function Filled({ text, terms }) {
  // Every second part is a code. The server made sure that each one is a term with a value.
  return text.split(/\[([a-z_]+)\]/).map((part, index) =>
    index % 2 ? (
      <strong key={index} className="font-semibold">
        {display(terms.find((term) => term.name === part))}
      </strong>
    ) : (
      part
    ),
  )
}

const kinds = {
  shares_held: whole,
  purchase_price: rupees,
  purchase_date: date,
  market_price: rupees,
  slab_percent: percent,
  long_term_gains_used: rupees,
  extra_accepted_percent: percent,
  accepted_percent: percent,
  right_price: rupees,
  new_price: rupees,
}

function Investor({ investor, fields }) {
  return (
    <dl className="grid grid-cols-2 gap-x-4 gap-y-3 rounded-lg bg-panel p-4 sm:grid-cols-4">
      {fields
        .filter(({ name }) => investor[name])
        .map(({ name, label }) => (
          <div key={name}>
            <dt className="text-sm text-muted">{label.replace(/ \([₹%]\)$/, '')}</dt>
            <dd className="font-semibold tabular-nums">{kinds[name](investor[name])}</dd>
          </div>
        ))}
    </dl>
  )
}
