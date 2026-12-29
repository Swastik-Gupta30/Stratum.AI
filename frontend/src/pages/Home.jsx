import { Link } from 'react-router'
import { useFilings, useMay, useSession } from '../api'
import { button } from '../components/looks'
import { FilingStatus, StatusMark } from '../components/StatusMark'
import { filters } from '../filingStatus'
import { Upload } from './filings/Upload'

/** What CAACE is, for anyone. People who are signed in can start from here too. */
export function Home() {
  const { data: session } = useSession()
  const mayUpload = useMay('ANALYST')
  return (
    <>
      <title>CAACE</title>
      <div className="grid grid-cols-1 items-center gap-10 lg:grid-cols-[minmax(0,6fr)_minmax(0,5fr)]">
        <div>
          <h1 className="text-4xl font-bold tracking-tight text-balance md:text-5xl">
            Read a corporate-action filing. See the proof for every number.
          </h1>
          <p className="mt-4 max-w-xl text-lg text-muted">
            CAACE’s agents find the price, dates and ratios in it. Code checks each one against
            the PDF, works out what it means for a shareholder and tests SEBI’s rules. Then a person
            decides.
          </p>
          {session && !session.user && (
            <div className="mt-6 flex flex-wrap gap-3">
              <Link to="/filings" className={`${button.main} inline-flex items-center`}>
                Sign in
              </Link>
              <Link to="/calculator" className={`${button.plain} inline-flex items-center`}>
                Open the calculator
              </Link>
            </div>
          )}
        </div>
        <Example />
      </div>

      {session?.user && (
        <div className="mt-12">
          {mayUpload && <Upload />}
          <Attention />
        </div>
      )}

      <h2 className="mt-14 mb-5 text-2xl font-bold tracking-tight">What happens to a filing</h2>
      <ol className="grid grid-cols-1 gap-x-8 gap-y-6 sm:grid-cols-2 lg:grid-cols-4">
        {steps.map(([title, text], index) => (
          <li key={title} className="border-t-2 border-ink pt-3">
            <h3 className="font-bold">
              {index + 1}. {title}
            </h3>
            <p className="mt-1 text-muted">{text}</p>
          </li>
        ))}
      </ol>
      <p className="mt-12 border-t border-line pt-4 text-sm text-muted">
        CAACE reads Indian filings of five types: tender-offer buybacks, open offers, rights issues,
        mergers and demergers. It gives information, not tax or investment advice.
      </p>
    </>
  )
}

const steps = [
  [
    'Agents read',
    'Three AI agents look for the price, the dates and the ratios. Each answer needs a word-for-word quote.',
  ],
  [
    'Code checks',
    'A quote that isn’t in the PDF proves nothing. Only code can mark a term as verified, and only code calculates.',
  ],
  [
    'Agents doubt',
    'A second AI model looks for values that mean something else. A supervisor sends an agent back where it is worth it.',
  ],
  [
    'You decide',
    'Correct a term, search again with a hint or ask the filing a question. Your approval creates the report.',
  ],
]

/** One term and its quote, from the made-up sample letter. */
function Example() {
  return (
    <figure className="overflow-hidden rounded-lg border border-line bg-panel">
      <div className="bg-white px-5 py-6 font-serif leading-relaxed text-[#121a2c]">
        …through the “Tender Offer” route{' '}
        <mark className="bg-[#ffec99] px-0.5">
          at a price of <span className="bg-[#ffc94d] whitespace-nowrap">₹ 640/-</span> (Rupees six hundred and forty
          only) per Equity Share
        </mark>{' '}
        payable in cash…
      </div>
      <div className="flex flex-wrap items-baseline justify-between gap-x-4 border-t border-line bg-page px-5 py-4">
        <span className="text-muted">Buyback price</span>
        <span className="text-xl font-bold">₹640</span>
        <span className="flex basis-full justify-between text-sm">
          <span className="flex gap-1.5 text-good">
            <span aria-hidden="true">
              <StatusMark ok />
            </span>
            <span className="mt-0.5">Verified</span>
          </span>
          <span className="mt-0.5 text-muted">Page 1</span>
        </span>
      </div>
      <figcaption className="border-t border-line px-5 py-3 text-sm text-muted">
        From the sample, the letter of a made-up company.
      </figcaption>
    </figure>
  )
}

/** The filings that wait for a person. Their own page has everything else, errors included. */
function Attention() {
  const { data = [] } = useFilings()
  const waiting = data.filter(filters.attention[1])
  if (waiting.length === 0) return null
  return (
    <section aria-label="Needs attention">
      <div className="mb-2 flex flex-wrap items-baseline justify-between gap-x-4">
        <h2 className="text-lg font-bold">Needs attention</h2>
        <Link
          to="/filings?show=attention"
          className="flex min-h-11 items-center underline underline-offset-4"
        >
          See all {waiting.length}
        </Link>
      </div>
      <ul className="divide-y divide-line rounded-lg border border-line">
        {waiting.slice(0, 4).map((filing) => (
          <li
            key={filing.id}
            className="flex flex-wrap items-center justify-between gap-x-6 px-4 py-1.5"
          >
            <Link
              to={`/filings/${filing.id}`}
              className="flex min-h-11 min-w-0 items-center font-semibold underline underline-offset-4 wrap-anywhere"
            >
              {filing.company_name ?? filing.filename}
            </Link>
            <FilingStatus filing={filing} />
          </li>
        ))}
      </ul>
    </section>
  )
}
