import { useAccuracy } from '../api'
import { LoadError } from '../components/LoadError'
import { Loading } from '../components/Loading'
import { StatusMark } from '../components/StatusMark'
import { eventTypes } from '../eventTypes'
import { date, whole } from './calculator/format'
import { display } from './filing/value'

/** How well CAACE reads real filings. The server works it out from saved AI replies. */
export function Accuracy() {
  const { data, error, refetch } = useAccuracy()
  return (
    <>
      <title>Accuracy · CAACE</title>
      <h1 className="text-3xl font-bold tracking-tight">Accuracy</h1>
      <p className="mt-2 mb-8 max-w-2xl text-muted">
        CAACE read these real filings, and its first result was compared with separately prepared
        answers. No person corrected CAACE. Mistakes are listed too.
      </p>
      {error ? (
        <LoadError error={error} onRetry={() => refetch()} />
      ) : data ? (
        <Results accuracy={data} />
      ) : (
        <Loading>Loading results…</Loading>
      )}
    </>
  )
}

const groups = [
  [
    'held_back',
    'New to CAACE',
    'Not opened until the code was final. This is the fair test.',
    'They are set aside for the next measurement, so CAACE’s AI has never seen them.',
  ],
  [
    'tuned',
    'Used while building',
    'The search and the checks were adjusted on these, so expect more here.',
    'Their answers are ready, but the free AI quota was used up.',
  ],
]

function Results({ accuracy }) {
  const { results, model, critic, agents, search, ask, last_fair_test: last } = accuracy
  return (
    <>
      <div className="grid gap-6 md:grid-cols-2">
        {groups.map(([key, title, note]) =>
          key === 'held_back' && accuracy[key].filings === 0 ? (
            <Total
              key={key}
              title="The last fair test"
              note={`Filings that were new to CAACE on ${date(last.read_on)}. They have helped to improve it since then, so this result stays as it was.`}
              total={{ ...last, not_read: [] }}
            />
          ) : (
            <Total key={key} title={title} note={note} total={accuracy[key]} />
          ),
        )}
      </div>
      {agents && <Agents agents={agents} />}
      {ask && <Ask ask={ask} isOld={accuracy.held_back.filings === 0} />}
      <Search search={search} />
      {groups.map(([key, title, , unread]) => {
        const listed = results.filter((result) => result.held_back === (key === 'held_back'))
        return (
          (listed.length > 0 || accuracy[key].not_read.length > 0) && (
            <section key={key} aria-label={title} className="mt-12">
              <h2 className="mb-3 text-xl font-bold">{title}</h2>
              {listed.length > 0 && (
                <ul className="divide-y divide-line rounded-lg border border-line">
                  {listed.map((result) => (
                    <Filing key={result.url} result={result} />
                  ))}
                </ul>
              )}
              {accuracy[key].not_read.length > 0 && (
                <p className="mt-3 text-sm text-muted">
                  Not read yet: {accuracy[key].not_read.join(', ')}. {unread}
                </p>
              )}
            </section>
          )
        )
      })}
      <section className="mt-12 max-w-2xl">
        <h2 className="mb-2 text-xl font-bold">How this is measured</h2>
        <ul className="list-disc space-y-1.5 pl-5 text-muted">
          <li>
            <strong>Right:</strong> marked Verified with the same value as the answer, or “Not
            found” where the filing really doesn’t say it.
          </li>
          <li>
            <strong>Needs a check:</strong> CAACE wasn’t sure and asks a person, even if its value
            is right.
          </li>
          <li>
            <strong>Wrong but Verified:</strong> the worst case, because nobody is asked to look.
          </li>
          <li>
            Each filing was read once, by {model} with {critic} as the critic. A second reading can
            differ.
          </li>
          <li>
            The answers were read from the PDFs without CAACE. Those of the new filings were
            compared with the PDFs a second time before CAACE read them.
          </li>
          <li>
            Most of the time is waiting for the limit per minute of the free AI plan.
          </li>
          <li>
            The AI’s replies are saved. Each release checks their quotes again with the current
            code, but doesn’t ask the AI again.
          </li>
        </ul>
      </section>
    </>
  )
}

const verdicts = {
  right: { ok: true, label: 'right', color: 'text-good' },
  unsure: { ok: 'check', label: 'need a check', color: 'text-check' },
  missed: { ok: null, label: 'missed', color: 'text-muted' },
  wrong: { ok: false, label: 'wrong but Verified', color: 'text-bad' },
}

function Verdict({ verdict, children }) {
  const { ok, color } = verdicts[verdict]
  return (
    <span className={`flex gap-1.5 ${color}`}>
      <span aria-hidden="true">
        <StatusMark ok={ok} />
      </span>
      <span className="mt-0.5">{children}</span>
    </span>
  )
}

/** One decimal, always rounded down: 94.96% must not look like 95%. */
const share = (part, all) => `${Math.floor((part / all) * 1000) / 10}%`

function Total({ title, note, total }) {
  const { filings, terms, counts, unsure_but_right: unsureButRight, not_read: notRead } = total
  return (
    <section aria-label={`${title}, together`} className="rounded-lg border border-line bg-panel p-5">
      <h2 className="font-bold">{title}</h2>
      <p className="text-sm text-muted">{note}</p>
      {terms === 0 ? (
        <p className="mt-4">Nothing measured yet.</p>
      ) : (
        <>
          <p className="mt-4 text-4xl font-bold tabular-nums">{share(counts.right, terms)} right</p>
          <p className="mt-1 tabular-nums">
            {counts.right} of {terms} terms in {filings} {filings === 1 ? 'filing' : 'filings'}
            {notRead.length > 0 && `. ${notRead.length} more not read yet`}
          </p>
          <ul className="mt-4 space-y-1">
            {['unsure', 'missed', 'wrong'].map((verdict) => (
              <li key={verdict}>
                <Verdict verdict={verdict === 'wrong' && !counts.wrong ? 'right' : verdict}>
                  {counts[verdict] || 'None'}{' '}
                  {counts[verdict] === 1 ? single[verdict] : verdicts[verdict].label}
                  {verdict === 'unsure' &&
                    unsureButRight > 0 &&
                    `, ${unsureButRight} with the right value`}
                </Verdict>
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
  )
}

function Agents({ agents }) {
  const { filings, terms, without_agents: before, with_agents: after } = agents
  return (
    <section aria-label="What the agents add" className="mt-12 max-w-2xl">
      <h2 className="mb-2 text-xl font-bold">What the agents add</h2>
      <p className="mb-3 text-muted">
        The same first AI answers, once with the quote check only, and once with the critic, the
        supervisor and the second look. {terms} terms in {filings}{' '}
        {filings === 1 ? 'filing' : 'filings'}.
      </p>
      <table className="w-full text-left tabular-nums">
        <thead className="text-sm text-muted">
          <tr>
            <td />
            {['Without agents', 'With agents'].map((heading) => (
              <th key={heading} scope="col" className="py-2 pl-3 text-right font-semibold">
                {heading}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {Object.entries({
            right: 'Right',
            unsure: 'Needs a check',
            missed: 'Missed',
            wrong: 'Wrong but Verified',
          }).map(([verdict, label]) => (
            <tr key={verdict} className="border-t border-line last:border-b">
              <th scope="row" className="py-2.5 font-normal">
                {label}
              </th>
              <td className="py-2.5 pl-3 text-right">{before[verdict]}</td>
              <td className="py-2.5 pl-3 text-right font-semibold">{after[verdict]}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  )
}

const askVerdicts = {
  right: ['Right', 'The answer is shown, or CAACE says that it isn’t in the filing.'],
  unsure: ['Shown with a doubt', 'The critic doubts what is shown.'],
  missed: ['Not answered', 'The filing says it but CAACE shows nothing, or CAACE failed.'],
  wrong: [
    'Not the expected answer',
    'Something else, or only a part of the answer, is shown without a doubt.',
  ],
}

function Ask({ ask, isOld }) {
  const { questions, counts, measured_on: measuredOn } = ask
  const open = questions.filter(({ answer }) => answer === null).length
  return (
    <section aria-label="Does Ask answer correctly?" className="mt-12 max-w-2xl">
      <h2 className="mb-2 text-xl font-bold">Does Ask answer correctly?</h2>
      <p className="mb-3 text-muted">
        {questions.length} everyday questions about the filings that were new to CAACE, on{' '}
        {date(measuredOn)}. They were written before any was asked, and each was asked once. For{' '}
        {open} of them the filing has no answer, so CAACE should say that.
        {isOld && ' Ask has been improved with these results since then, so they stay as they were.'}
      </p>
      <Table
        head={['Result', 'Questions']}
        rows={Object.entries(askVerdicts).map(([verdict, [name]]) => ({
          name,
          cells: [`${counts[verdict]} of ${questions.length}`],
        }))}
      />
      <details className="mt-3">
        <summary className="cursor-pointer text-sm font-semibold">Every question</summary>
        <ul className="mt-2 space-y-4 text-sm">
          {questions.map(({ company, question, answer, verdict, shown, error }) => (
            <li key={company + question}>
              <p className="font-semibold">{question}</p>
              <p className="text-muted">
                {company} · {askVerdicts[verdict][0]}. {verdict !== 'right' && askVerdicts[verdict][1]}
              </p>
              <p>Right answer: {answer ?? 'The filing doesn’t say.'}</p>
              <p>CAACE: {error ?? (shown.join(' ') || 'Nothing found.')}</p>
            </li>
          ))}
        </ul>
      </details>
    </section>
  )
}

function Search({ search }) {
  const { ways, questions, terms, filings, not_found: notFound, measured_on: measuredOn } = search
  return (
    <section aria-label="Does the search find the right place?" className="mt-12 max-w-2xl">
      <h2 className="mb-2 text-xl font-bold">Does the search find the right place?</h2>
      <p className="mb-3 text-muted">
        The AI only reads the passages that the search picks. These tables count how often they hold
        the proof of a value: {terms} values in {filings} filings, on {date(measuredOn)}. CAACE was
        built with these filings, so expect less on others.
      </p>
      <h3 className="mt-6 mb-1 font-bold">For questions</h3>
      <p className="mb-2 text-muted">
        One everyday question for each value, such as “When will I get the money?”. Each row adds one
        thing to the row above. The last one is what CAACE does.
      </p>
      <Table
        head={['Search', 'Best passage', 'In the best 5']}
        rows={questions.map(({ step, first, top_five: topFive }, index) => ({
          name: index === 0 ? step : `+ ${step}`,
          cells: [share(first, terms), share(topFive, terms)],
          isUsed: index === questions.length - 1,
        }))}
      />
      <h3 className="mt-8 mb-1 font-bold">For the first reading</h3>
      <p className="mb-2 text-muted">
        Here CAACE knows how filings usually word each term, so it searches by key phrases, by BM25
        and by the meaning of small pieces. The first row is what CAACE does.
      </p>
      <Table
        head={['Search', 'Found', 'Share']}
        rows={ways.map(({ way, found }, index) => ({
          name: way,
          cells: [`${found} of ${terms}`, share(found, terms)],
          isUsed: index === 0,
        }))}
      />
      {notFound.length > 0 && (
        <details className="mt-3">
          <summary className="cursor-pointer text-sm font-semibold">
            What CAACE’s search doesn’t bring up
          </summary>
          <ul className="mt-2 space-y-1 text-sm text-muted">
            {notFound.map(({ company, labels }) => (
              <li key={company}>
                {company}: {labels.join(', ')}
              </li>
            ))}
          </ul>
        </details>
      )}
    </section>
  )
}

function Filing({ result }) {
  const { company, event_type: type, url, counts, misses, failure } = result
  const all = Object.values(counts).reduce((sum, count) => sum + count)
  return (
    <li className="px-4 py-4">
      <div className="flex flex-wrap items-baseline justify-between gap-x-6 gap-y-1">
        <h3 className="min-w-0 font-semibold wrap-anywhere">
          <a href={url} target="_blank" rel="noreferrer" className="underline underline-offset-4">
            {company}
            <span className="sr-only"> (the filing, opens in a new tab)</span>
          </a>
        </h3>
        <p className="font-semibold tabular-nums">
          {counts.right} of {all} right
        </p>
      </div>
      <p className="mt-1 text-sm text-muted tabular-nums">
        {eventTypes[type].name} · {result.pages} pages · {result.seconds} s · {result.calls} AI calls,{' '}
        {whole(result.tokens)} tokens · read on {date(result.read_on)}
      </p>
      {failure && <p className="mt-2 text-bad">Reading failed: {failure}</p>}
      {result.cut_short && (
        <p className="mt-2 text-sm">
          The free AI quota ran out during this reading, so the agents’ second look is missing.
        </p>
      )}
      {!failure && misses.length > 0 && (
        <ul className="mt-3 space-y-2.5">
          {misses.map((miss) => (
            <li key={miss.label} className="flex gap-1.5">
              <span className={verdicts[miss.verdict].color} aria-hidden="true">
                <StatusMark ok={verdicts[miss.verdict].ok} />
              </span>
              <div className="min-w-0 wrap-anywhere">
                <p>
                  <strong className="font-semibold">{miss.label}</strong>, {single[miss.verdict]}.{' '}
                  {miss.is_right
                    ? `${display(miss)} is right.`
                    : `CAACE: ${display(miss) ?? 'nothing'}. In the filing: ${miss.answer ? display({ ...miss, value: miss.answer }) : 'not stated'}.`}
                </p>
                {miss.note && <p className="text-sm text-muted">{miss.note}</p>}
              </div>
            </li>
          ))}
        </ul>
      )}
    </li>
  )
}

const single = { unsure: 'needs a check', missed: 'missed', wrong: 'wrong but Verified' }

function Table({ head, rows }) {
  return (
    <table className="w-full text-left tabular-nums">
      <thead className="text-sm text-muted">
        <tr>
          {head.map((title, index) => (
            <th
              key={title}
              scope="col"
              className={`py-2 font-semibold ${index === 0 ? '' : 'pl-3 text-right'}`}
            >
              {title}
            </th>
          ))}
        </tr>
      </thead>
      <tbody>
        {rows.map(({ name, cells, isUsed }) => (
          <tr
            key={name}
            className={`border-t border-line last:border-b ${isUsed ? 'font-semibold' : ''}`}
          >
            <th scope="row" className={`py-2.5 ${isUsed ? 'font-semibold' : 'font-normal'}`}>
              {name}
            </th>
            {cells.map((cell, index) => (
              <td key={index} className="py-2.5 pl-3 text-right whitespace-nowrap">
                {cell}
              </td>
            ))}
          </tr>
        ))}
      </tbody>
    </table>
  )
}
