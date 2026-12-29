import { StatusMark } from '../../components/StatusMark'
import { readingSteps } from '../../filingStatus'
import { agentNames } from './agentNames'

const people = {
  IN_REVIEW: ['now', 'Your team decides'],
  SEARCHING: ['done', 'Gave a hint'],
  FINALISING: ['done', 'Approved'],
  COMPLETED: ['done', 'Approved'],
  REJECTED: ['done', 'Rejected'],
}

/** What to show for an agent: how it looks, and the same in words. */
function stateOf(filing, agent) {
  const { status, working, agent_steps: steps } = filing
  if (working === agent) return ['working', 'Working']
  if (steps.some((step) => step.agent === agent)) return ['done', 'Done']
  if (status === 'FAILED') return ['off', 'Not run']
  if (readingSteps.includes(status)) return ['off', 'Waiting']
  if (agent === 'memory' || agent === 'writer') {
    if (status === 'REJECTED') return ['off', 'Not needed']
    return ['off', status === 'COMPLETED' ? 'No record' : 'Waiting']
  }
  // Without proven terms there is nothing for the critic, and without problems nobody to send.
  const wasRecorded = steps.some((step) => step.round === 0)
  const optional = agent === 'critic' || agent === 'supervisor'
  return ['off', wasRecorded && optional ? 'Not needed' : 'No record']
}

/** A short line to the agent before it, across the gap. */
const fromLeft =
  "relative before:absolute before:top-1/2 before:right-full before:w-2 before:border-t before:border-control before:content-['']"

/** Who works on a filing, in which order, and who is busy right now. */
export function Flow({ filing }) {
  const agent = (id, className) => {
    const [look, text] = stateOf(filing, id)
    return <Node name={agentNames[id]} look={look} text={text} className={className} />
  }
  const [look, text] = people[filing.status] ?? ['off', filing.status === 'FAILED' ? 'Not run' : 'Waiting']
  return (
    <div>
      <ol aria-label="Agents" className="grid grid-cols-3 gap-x-2 text-sm">
        {agent('reader', 'col-span-3')}
        <Lines>
          <path d="M150 0V12M50 24V12H250V24M150 12V24" />
        </Lines>
        {agent('price')}
        {agent('dates')}
        {agent('entitlement')}
        <Lines>
          <path d="M50 0V24M150 0V12M235 0V12H50" />
          <path d="M268 24V0" strokeDasharray="3 3" />
        </Lines>
        {agent('check')}
        {agent('critic', fromLeft)}
        {agent('supervisor', fromLeft)}
        <Lines>
          <path d="M150 0V24M250 0V12H150" />
        </Lines>
        <Node name="Person" look={look} text={text} className="col-span-3" />
        <Lines>
          <path d="M150 0V12M75 24V12H225V24" />
        </Lines>
        <li className="col-span-3">
          <ol className="grid grid-cols-2 gap-x-2">
            {agent('memory')}
            {agent('writer')}
          </ol>
        </li>
      </ol>
      <p className="mt-3 text-sm text-muted">
        Dashed: the supervisor can send agents back once. With a hint, a person can do so any time
        during the review.
      </p>
    </div>
  )
}

const boxes = {
  working: 'border-changed bg-page shadow-[0_0_0_1px_var(--color-changed)]',
  now: 'border-check bg-page shadow-[0_0_0_1px_var(--color-check)]',
  done: 'border-control bg-page',
  off: 'border-line border-dashed text-muted',
}

function Node({ name, look, text, className = '' }) {
  return (
    <li
      aria-current={look === 'working' ? 'step' : undefined}
      className={`flex min-w-0 flex-col items-center rounded-md border px-1 py-2 text-center ${boxes[look]} ${className}`}
    >
      <span className="font-semibold">{name}</span>
      <span className="mt-0.5 flex items-center justify-center gap-1.5 text-muted">
        {look === 'working' && <Spinner />}
        {(look === 'done' || look === 'now') && (
          <span aria-hidden="true">
            <StatusMark ok={look === 'done' || 'check'} />
          </span>
        )}
        {text}
      </span>
    </li>
  )
}

export function Spinner() {
  return (
    <span
      aria-hidden="true"
      className="inline-block size-4 flex-none rounded-full border-2 border-line border-t-changed motion-safe:animate-spin"
    />
  )
}

/** The lines between two rows. They stretch with the page, but stay equally thick. */
function Lines({ children }) {
  return (
    <li role="presentation" aria-hidden="true" className="col-span-3 h-6">
      <svg
        viewBox="0 0 300 24"
        preserveAspectRatio="none"
        className="size-full fill-none stroke-control *:[vector-effect:non-scaling-stroke]"
      >
        {children}
      </svg>
    </li>
  )
}
