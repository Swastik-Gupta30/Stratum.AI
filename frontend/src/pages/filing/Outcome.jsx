import { LoadError } from '../../components/LoadError'
import { Loading } from '../../components/Loading'
import { eventTypes } from '../../eventTypes'
import { Form } from '../calculator/Form'
import { ResultAnswer, ResultDetails } from './Result'

const section = {
  title: 'The investor',
  note: 'Made up, to show what this means for a shareholder. Change anything: it only changes this view, and the report if you approve from here.',
}

export function Outcome({ eventType, outcome, outdated, investor, onChange }) {
  const { data, error, refetch } = outcome
  if (error) return <LoadError error={error} onRetry={() => refetch()} />
  if (!data) return <Loading>Calculating…</Loading>
  // Problems with a term have its label. The others belong to an input of the form.
  const errors = Object.fromEntries(
    data.problems.filter(({ label }) => !label).map((problem) => [problem.field, problem]),
  )
  const { investor: fields } = eventTypes[eventType]
  return (
    <div className="space-y-8">
      <div role="status" className="rounded-lg bg-navy px-5 py-4 text-white">
        {data.result ? <ResultAnswer result={data.result} /> : <NoResult problems={data.problems} fields={fields} />}
      </div>
      <Form sections={[{ ...section, fields }]} values={investor} errors={errors} onChange={onChange} />
      {data.result && (
        <div aria-busy={outdated} className={outdated ? 'opacity-60' : ''}>
          <ResultDetails result={data.result} showChecks={false} />
        </div>
      )}
    </div>
  )
}

export function NoResult({ problems, fields }) {
  const labelsOf = (found) =>
    found.map(({ field }) => fields.find(({ name }) => name === field)?.label ?? field).join(', ')
  const missing = problems.filter((problem) => !problem.label && problem.missing)
  const terms = problems.filter(({ label }) => label)
  return (
    <>
      <p className="text-lg font-bold">No result yet</p>
      {terms.length > 0 ? (
        <ul className="mt-1 space-y-1 text-sm">
          {terms.map(({ field, label, message }) => (
            <li key={field}>
              {label}: {message}
            </li>
          ))}
        </ul>
      ) : (
        <p className="mt-1 text-sm">
          {missing.length > 0
            ? `Enter for the investor: ${labelsOf(missing)}.`
            : `Check for the investor: ${labelsOf(problems)}.`}
        </p>
      )}
    </>
  )
}
