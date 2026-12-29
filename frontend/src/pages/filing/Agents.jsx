import { agentName } from './agentNames'
import { Flow } from './Flow'
import { when } from './value'

const jobs = {
  reader: 'Code, not AI',
  check: 'Code, not AI',
  critic: 'A second AI model',
}

const roundNames = ['First reading', 'Second look', 'After the approval']

/** The rounds in the order they happened. From 3 on, each one is a search with a hint. */
function roundsOf({ agent_steps: steps, history }) {
  const searches = history.filter((event) => event.action === 'SEARCHED').reverse()
  return [...new Set(steps.map((step) => step.round))].map((round) => {
    const search = searches[round - roundNames.length]
    return {
      round,
      name: roundNames[round] ?? `Search again: ${search.label}`,
      hint: search && `${search.by}: “${search.reason}”`,
      turns: turnsOf(steps.filter((step) => step.round === round)),
    }
  })
}

/** Neighbouring steps of the same agent belong together. */
function turnsOf(steps) {
  const turns = []
  for (const step of steps) {
    const last = turns.at(-1)
    if (last?.agent === step.agent) last.steps.push(step)
    else turns.push({ agent: step.agent, steps: [step] })
  }
  return turns
}

export function Agents({ filing }) {
  if (filing.agent_steps.length === 0 && !filing.working) {
    return <p>Nothing to show. This filing was read before CAACE had its critic and supervisor.</p>
  }
  return (
    <>
      <Flow filing={filing} />
      <AgentLog filing={filing} />
    </>
  )
}

/** Everything the agents did, in their own words. */
export function AgentLog({ filing }) {
  return roundsOf(filing).map(({ round, name, hint, turns }) => (
    <section key={round} aria-label={name} className="mt-8">
      <h2 className="mb-3 text-lg font-bold">{name}</h2>
      {hint && <p className="-mt-2 mb-3 wrap-anywhere text-muted">{hint}</p>}
      <ol className="divide-y divide-line rounded-lg border border-line bg-page">
        {turns.map(({ agent, steps }) => (
          <li key={`${agent} ${steps[0].at}`} className="px-4 py-3 wrap-anywhere">
            <p className="flex flex-wrap items-baseline gap-x-2">
              <strong className="font-semibold">{agentName(filing, agent)}</strong>
              {jobs[agent] && <span className="text-sm text-muted">{jobs[agent]}</span>}
              <time dateTime={steps[0].at} className="ml-auto text-sm text-muted">
                {when(steps[0].at)}
              </time>
            </p>
            {steps.map((step) => (
              <p key={step.at} className="mt-1">
                {step.text}
              </p>
            ))}
          </li>
        ))}
      </ol>
    </section>
  ))
}
