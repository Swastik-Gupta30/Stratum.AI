import { when } from './value'

/** The names of the agents in the `agent_steps` table. */
const agentNames = {
  price: 'Price agent',
  dates: 'Dates agent',
  entitlement: 'Entitlement agent',
  check: 'Quote check',
  critic: 'Critic',
  supervisor: 'Supervisor',
  memory: 'Memory',
}

const jobs = {
  check: 'Code, not AI',
  critic: 'A second AI model',
}

const roundNames = ['First reading', 'Second look', 'After the approval']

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

export function Agents({ steps }) {
  if (steps.length === 0) {
    return <p>Nothing to show. This filing was read before CAACE had its critic and supervisor.</p>
  }
  const rounds = roundNames
    .map((name, round) => ({ name, turns: turnsOf(steps.filter((step) => step.round === round)) }))
    .filter(({ turns }) => turns.length > 0)
  return (
    <div className="space-y-8">
      {rounds.map(({ name, turns }) => (
        <section key={name} aria-label={name}>
          <h2 className="mb-3 text-lg font-bold">{name}</h2>
          <ol className="divide-y divide-line rounded-lg border border-line">
            {turns.map(({ agent, steps }) => (
              <li key={`${agent} ${steps[0].at}`} className="px-4 py-3 wrap-anywhere">
                <p className="flex flex-wrap items-baseline gap-x-2">
                  <strong className="font-semibold">{agentNames[agent]}</strong>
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
      ))}
    </div>
  )
}
