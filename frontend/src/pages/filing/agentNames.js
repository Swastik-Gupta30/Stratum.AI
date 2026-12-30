import { eventTypes } from '../../eventTypes'

/** The agents, by their names in the `agent_steps` table and in `filings.working`. */
const names = {
  reader: 'PDF reader',
  price: 'Price agent',
  dates: 'Dates agent',
  entitlement: 'Entitlement agent',
  check: 'Quote check',
  critic: 'Critic',
  supervisor: 'Supervisor',
  auditor: 'Auditor',
  memory: 'Memory',
  writer: 'Report writer',
}

export const agentName = (filing, agent) =>
  (agent === 'entitlement' && eventTypes[filing.event_type].lastAgent) || names[agent]
