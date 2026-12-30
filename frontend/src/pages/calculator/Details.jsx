import { StatusMark } from '../../components/StatusMark'
import { RuleText } from './RuleText'
import { date, difference, isZero, percent, rupees, whole } from './format'

/** `showChecks` is false where the checks have a place of their own. */
export function Details({ result, showChecks = true }) {
  return (
    <div className="space-y-10">
      <Warnings warnings={result.warnings} />
      <AcceptedShares result={result} />
      <Comparison result={result} />
      <TaxRule result={result} />
      {showChecks && <Checks checks={result.checks} />}
      <Limits />
    </div>
  )
}

export function Warnings({ warnings }) {
  return warnings.map((warning) => (
    <p key={warning} className="rounded-lg border border-bad/30 bg-bad-soft px-4 py-3">
      <strong>Warning:</strong> {warning}
    </p>
  ))
}

export function Section({ title, children }) {
  return (
    <section>
      <h2 className="mb-3 text-lg font-bold">{title}</h2>
      {children}
    </section>
  )
}

function Source({ href, children }) {
  return (
    <a href={href} target="_blank" rel="noreferrer" className="underline underline-offset-4">
      {children}
      <span className="sr-only"> (opens in a new tab)</span>
    </a>
  )
}

function AcceptedShares({ result }) {
  if (result.kind === 'open_offer') {
    const rows = [
      ['Accepted', whole(result.accepted_shares)],
      ['Returned', whole(result.returned_shares)],
    ]
    return <Accepted title="Shares accepted" rows={rows} />
  }
  const small = result.category === 'small'
  const rows = [
    ['Entitlement', percent(result.entitlement_percent)],
    ['Entitled', whole(result.entitled_shares)],
    ['Extra accepted', whole(result.extra_accepted_shares)],
    ['Returned', whole(result.returned_shares)],
  ]
  return (
    <Accepted title="Shares accepted" rows={rows}>
      You count as {small ? 'a small shareholder' : 'a general shareholder'}: your shares were worth{' '}
      {rupees(result.holding_value_on_record_date)} on the record date, and the limit for small
      shareholders is ₹2,00,000.
    </Accepted>
  )
}

/** A few numbers side by side: [name, value]. */
export function Accepted({ title, rows, children }) {
  return (
    <Section title={title}>
      <dl className="grid grid-cols-2 gap-x-4 gap-y-4 rounded-lg bg-panel p-4 sm:grid-cols-4">
        {rows.map(([name, value]) => (
          <div key={name}>
            <dt className="text-sm text-muted">{name}</dt>
            <dd className="text-xl font-bold tabular-nums">{value}</dd>
          </div>
        ))}
      </dl>
      {children && <p className="mt-2 text-sm text-muted">{children}</p>}
    </Section>
  )
}

function Comparison({ result }) {
  const { tender, sell } = result
  const used = (key) => !isZero(tender[key]) || !isZero(sell[key])
  const rows = [
    ['Amount received', 'received', rupees],
    ['Purchase cost', 'cost', rupees],
    used('exemption_used') && ['Tax-free part of the gain', 'exemption_used', rupees],
    ['Taxable amount', 'taxable', rupees],
    ['Tax rate', 'rate_percent', percent],
    ['Income tax', 'income_tax', rupees],
    ['Cess (4% of tax)', 'cess', rupees],
    ['Left after tax', 'after_tax', rupees],
    used('capital_loss') && ['Capital loss to use later', 'capital_loss', rupees],
  ].filter(Boolean)
  return (
    <Section title="Tendering or selling">
      <div className="overflow-x-auto rounded-lg border border-line">
        <table className="w-full tabular-nums">
          <thead className="bg-panel text-sm text-muted">
            <tr>
              <th scope="col" className="px-3 py-2.5 text-left font-semibold">
                {whole(result.accepted_shares)} accepted
              </th>
              <th scope="col" className="px-3 py-2.5 text-right font-semibold">
                Tender
              </th>
              <th scope="col" className="px-3 py-2.5 text-right font-semibold">
                Sell
              </th>
            </tr>
          </thead>
          <tbody>
            {rows.map(([name, key, format]) => (
              <tr
                key={key}
                className={`border-t border-line ${key === 'after_tax' ? 'bg-panel font-bold' : 'font-normal'}`}
              >
                <th scope="row" className="px-3 py-2.5 text-left [font-weight:inherit]">
                  {name}
                </th>
                <td className="px-3 py-2.5 text-right">{format(tender[key])}</td>
                <td className="px-3 py-2.5 text-right">{format(sell[key])}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <ul className="mt-3 space-y-1 text-sm">
        <li>Before tax, tendering brings you {difference(result.gain_before_tax)}.</li>
        <li>
          After tax, it brings you {difference(result.gain_after_tax)}. Measured against the market
          value of your whole holding, that is {percent(result.gain_percent_of_holding)}.
        </li>
        {result.annualised_note && (
          <li>
            Per year: {result.annualised_percent && `${percent(result.annualised_percent)}. `}
            {result.annualised_note}
          </li>
        )}
      </ul>
    </Section>
  )
}

function TaxRule({ result }) {
  const { regime, sale_rates: rates } = result
  return (
    <Section title="Tax rules used">
      <div className="space-y-4 rounded-lg border border-line p-4">
        {regime && (
          <div>
            <h3 className="font-semibold">Tendering: {regime.title.toLowerCase()}</h3>
            <p className="mt-1">{regime.summary}</p>
            <p className="mt-1 text-sm text-muted">
              {regime.end
                ? `Buybacks paid up to ${date(regime.end)}`
                : `Buybacks paid from ${date(regime.start)}`}
              . <Source href={regime.url}>{regime.reference}</Source>
            </p>
          </div>
        )}
        <div>
          <h3 className="font-semibold">
            {regime ? 'Selling' : 'Tendering and selling'}: taxed as capital gains
          </h3>
          <p className="mt-1">
            {result.long_term
              ? `Held for more than 12 months: ${percent(rates.long_term_percent)} on gains above ${rupees(rates.long_term_exemption)} a year.`
              : `Held for 12 months or less: ${percent(rates.short_term_percent)} of the gain.`}
          </p>
          <p className="mt-1 text-sm text-muted">
            <Source href={rates.url}>{rates.reference}</Source>
          </p>
        </div>
      </div>
    </Section>
  )
}

const outcomes = {
  pass: { ok: true, label: 'Pass' },
  fail: { ok: false, label: 'Fail' },
  not_checked: { ok: null, label: 'Not checked' },
}

/** `children` can add something to a check: it gets the check. */
export function Checks({ checks, children }) {
  if (checks.length === 0) {
    return (
      <Section title="SEBI checks">
        <p>
          CAACE has no checks for this type of filing. A tribunal decides about a merger or a
          demerger, and most of its conditions can’t be read from one document.
        </p>
      </Section>
    )
  }
  return (
    <Section title="SEBI checks">
      <ul className="divide-y divide-line rounded-lg border border-line">
        {checks.map((check) => {
          const { ok, label } = outcomes[check.result]
          return (
            <li key={check.id} className="flex gap-3 px-4 py-3">
              <StatusMark ok={ok} label={label} />
              <div className="min-w-0">
                <p className="font-semibold">{check.title}</p>
                <p>
                  {label}. {check.reason}
                </p>
                <p className="mt-0.5 text-sm text-muted">
                  <Source href={check.url}>{check.reference}</Source>
                </p>
                {children?.(check)}
                <RuleText id={check.id} title={check.title} />
              </div>
            </li>
          )
        })}
      </ul>
      <p className="mt-2 text-sm text-muted">
        Working days follow SEBI's own holiday list, which differs from the stock exchanges'.
      </p>
    </Section>
  )
}

function Limits() {
  return (
    <Section title="What this leaves out">
      <p className="text-muted">
        This is for resident individuals who aren't promoters. It leaves out surcharge, rebates,
        brokerage and securities transaction tax, and assumes a market sale on the payment date. It
        is information, not tax or investment advice.
      </p>
    </Section>
  )
}
