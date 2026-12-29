import { Accepted, Checks, Details, Section, Warnings } from '../calculator/Details'
import { difference, isZero, isNegative, rupees, whole, withoutSign } from '../calculator/format'
import { Answer } from '../calculator/Verdict'

// The result of a buyback or an open offer compares tendering with selling. The calculator shows
// those. A rights issue, a merger and a demerger have results of their own.

/** The answer in a sentence or two. */
export function ResultAnswer({ result }) {
  if (result.kind === 'rights') return <RightsAnswer result={result} />
  if (result.kind === 'swap') return <SwapAnswer result={result} />
  return <Answer result={result} />
}

/** `showChecks` is false where the checks have a place of their own. */
export function ResultDetails({ result, showChecks = true }) {
  if (result.kind !== 'rights' && result.kind !== 'swap') {
    return <Details result={result} showChecks={showChecks} />
  }
  return (
    <div className="space-y-10">
      <Warnings warnings={result.warnings} />
      {result.kind === 'rights' ? <Rights result={result} /> : <Swap result={result} />}
      {showChecks && <Checks checks={result.checks} />}
    </div>
  )
}

const shares = (count, name = 'share') => `${whole(count)} ${name}${count === 1 ? '' : 's'}`

function Lines({ title, children }) {
  return (
    <>
      <p className="text-lg leading-snug font-bold md:text-xl">{title}</p>
      <p className="mt-1 text-sm">{children}</p>
    </>
  )
}

function RightsAnswer({ result }) {
  const { entitled_shares: entitled, right_worth: right, price_after: after, nothing } = result
  if (entitled === 0) {
    return (
      <Lines title="This holding is too small to get a new share">
        One can still apply for extra shares, but nobody is entitled to them.
      </Lines>
    )
  }
  if (isZero(right)) {
    return (
      <Lines title="The rights have no value at this market price">
        The new shares cost no less than shares on the stock exchange.
      </Lines>
    )
  }
  return (
    <Lines title={`Doing nothing loses ${rupees(withoutSign(nothing.change))} in value`}>
      The holding may buy {shares(entitled, 'new share')}. Each right is worth {rupees(right)} in
      theory, because a share should cost {rupees(after)} after the issue.
    </Lines>
  )
}

function Rights({ result }) {
  const choices = [result.buy, result.sell, result.nothing]
  const rows = [
    ['Shares afterwards', ({ shares }) => whole(shares)],
    ['You pay', ({ paid }) => rupees(paid)],
    ['You get for the rights', ({ received }) => rupees(received)],
    ['Worth of the shares', ({ worth }) => rupees(worth)],
    ['Change against before', ({ change }) => signed(change)],
  ]
  return (
    <>
      <Section title="The three choices">
        <div className="overflow-x-auto rounded-lg border border-line" tabIndex={0} role="group" aria-label="The three choices, side by side">
          <table className="w-full tabular-nums">
            <thead className="bg-panel text-sm text-muted">
              <tr>
                <td />
                {['Buy the new shares', 'Sell the rights', 'Do nothing'].map((choice) => (
                  <th key={choice} scope="col" className="px-3 py-2.5 text-right font-semibold">
                    {choice}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map(([name, show], index) => (
                <tr
                  key={name}
                  className={`border-t border-line ${index === rows.length - 1 ? 'bg-panel font-bold' : 'font-normal'}`}
                >
                  <th scope="row" className="px-3 py-2.5 text-left [font-weight:inherit]">
                    {name}
                  </th>
                  {choices.map((choice, at) => (
                    <td key={at} className="px-3 py-2.5 text-right whitespace-nowrap">
                      {show(choice)}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="mt-3 text-sm">
          The shares were worth {rupees(result.worth_before)} before. The price after the issue is
          the average of the old shares at the market price and the new ones at the issue price.
        </p>
      </Section>
      <Section title="What this leaves out">
        <p className="text-muted">
          Tax, brokerage and every other reason for a price to move. The real price after the issue
          will differ from the one in theory. This is information, not tax or investment advice.
        </p>
      </Section>
    </>
  )
}

const signed = (amount) =>
  isZero(amount)
    ? rupees('0')
    : `${isNegative(amount) ? '−' : '+'}${rupees(withoutSign(amount))}`

function SwapAnswer({ result }) {
  const { new_shares: count, change, note } = result
  const worth =
    change === null
      ? ''
      : isZero(change)
        ? ', worth the same as before'
        : `, worth ${difference(change)} than before`
  return (
    <Lines title={`The holding brings ${shares(count, 'new share')}${worth}`}>{note}</Lines>
  )
}

function Swap({ result }) {
  const rows = [
    ['New shares', whole(result.new_shares)],
    // Zeros at the end say nothing: 0.9500 is 0.95.
    ['Part of a share left over', result.fraction.replace(/\.?0+$/, '')],
    result.worth_before && ['Worth of the shares now', rupees(result.worth_before)],
    result.worth_after && ['Worth of the new shares', rupees(result.worth_after)],
  ].filter(Boolean)
  return (
    <>
      <Accepted title="The exchange" rows={rows} />
      <Section title="What this leaves out">
        <p className="text-muted">
          Tax and brokerage. Usually nobody gets a part of a share: those parts are added up and
          sold, and everyone gets their share of the money. The filing says how. This is
          information, not tax or investment advice.
        </p>
      </Section>
    </>
  )
}
