import { button } from '../../components/looks'
import { difference, percent, rupees, whole } from '../calculator/format'

const amounts = [
  ['Shares accepted', (result) => whole(result.accepted_shares)],
  ['Left after tax if you tender', (result) => rupees(result.tender.after_tax)],
  ['Left after tax if you sell', (result) => rupees(result.sell.after_tax)],
  ['Tendering brings, after tax', (result) => difference(result.gain_after_tax)],
  ['As a share of the holding', (result) => percent(result.gain_percent_of_holding)],
]
const checkNames = { pass: 'Pass', fail: 'Fail', not_checked: 'Not checked' }

/** What the last correction did to the outcome and the checks. `after` is null while loading. */
export function Change({ before, after, onClose }) {
  const rows = after
    ? [
        ...amounts.map(([name, show]) => [
          name,
          ...[before, after].map((outcome) =>
            outcome?.result ? show(outcome.result) : 'No result',
          ),
        ]),
        ...after.checks.map((check) => [
          check.title,
          checkNames[before?.checks.find(({ id }) => id === check.id)?.result],
          checkNames[check.result],
        ]),
      ].filter(([, old, now]) => old !== now)
    : []
  return (
    <section
      role="status"
      aria-label="Effect of the correction"
      className="border-t border-line bg-panel px-4 py-3"
    >
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h3 className="font-bold">What this changes</h3>
        <button type="button" onClick={onClose} className={button.plain}>
          Close
        </button>
      </div>
      {!after && <p className="mt-2">Calculating…</p>}
      {after && rows.length === 0 && (
        <p className="mt-2">Nothing in the outcome or the checks.</p>
      )}
      {rows.length > 0 && (
        <table className="mt-3 w-full text-left text-sm tabular-nums">
          <thead className="text-muted">
            <tr>
              {['', 'Before', 'Now'].map((heading) => (
                <th key={heading} scope="col" className="py-1.5 pr-3 font-semibold last:pr-0">
                  {heading}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map(([name, old, now]) => (
              <tr key={name} className="border-t border-line align-top">
                <th scope="row" className="py-2 pr-3 font-normal">
                  {name}
                </th>
                <td className="py-2 pr-3 text-muted">{old}</td>
                <td className="py-2 font-semibold">{now}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  )
}
