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
  ['held_back', 'New to CAACE', 'Not opened until the code was final. This is the fair test.'],
  ['tuned', 'Used while building', 'The search and the checks were adjusted on these, so expect more here.'],
]

function Results({ accuracy }) {
  const { results, model, critic } = accuracy
  return (
    <>
      <div className="grid gap-6 md:grid-cols-2">
        {groups.map(([key, title, note]) => (
          <Total key={key} title={title} note={note} total={accuracy[key]} />
        ))}
      </div>
      {groups.map(([key, title]) => {
        const listed = results.filter((result) => result.held_back === (key === 'held_back'))
        return (
          listed.length > 0 && (
            <section key={key} aria-label={title} className="mt-12">
              <h2 className="mb-3 text-xl font-bold">{title}</h2>
              <ul className="divide-y divide-line rounded-lg border border-line">
                {listed.map((result) => (
                  <Filing key={result.url} result={result} />
                ))}
              </ul>
              {accuracy[key].not_read.length > 0 && (
                <p className="mt-3 text-sm text-muted">
                  Not read yet: {accuracy[key].not_read.join(', ')}. Their answers are ready, but the
                  free AI quota was used up.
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
            The answers were read from the PDFs without CAACE. No person has checked them yet.
          </li>
          <li>
            Most of the time is waiting for the limit per minute of the free AI plan.
          </li>
          <li>
            The AI’s replies are saved. This page checks them again with the current code each time
            it is released.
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
