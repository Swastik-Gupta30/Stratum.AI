import { useEffect, useState } from 'react'
import { duration, readingTime, statusNames } from '../../filingStatus'
import { AgentLog } from './Agents'
import { agentName } from './agentNames'
import { Flow } from './Flow'

/** What the agents are doing right now, while a filing is read or its report is written. */
export function Working({ filing }) {
  const { status, working } = filing
  const finalising = status === 'FINALISING'
  const { start } = readingTime(filing)
  return (
    <div className="mb-6 rounded-lg border border-line bg-panel p-4 sm:p-5">
      <h2 className="text-lg font-bold">
        {finalising ? 'Approved. Writing the report' : 'Reading this filing'}
      </h2>
      <p role="status" className="mt-1">
        {working ? `Working now: ${agentName(filing, working)}` : statusNames[status]}
      </p>
      {!finalising && (
        <>
          <p className="mt-1 mb-4 text-muted">
            {start && <Elapsed since={start} />}This usually takes a few minutes. You can leave this
            page and come back.
          </p>
          <Flow filing={filing} />
          <AgentLog filing={filing} />
        </>
      )}
    </div>
  )
}

function Elapsed({ since }) {
  const [now, setNow] = useState(() => new Date())
  useEffect(() => {
    const timer = setInterval(() => setNow(new Date()), 1000)
    return () => clearInterval(timer)
  }, [])
  return <span className="tabular-nums">{duration(since, now)} so far. </span>
}
