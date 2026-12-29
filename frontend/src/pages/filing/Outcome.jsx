import { LoadError } from '../../components/LoadError'
import { Loading } from '../../components/Loading'
import { Details } from '../calculator/Details'
import { investorSection } from '../calculator/fields'
import { Form } from '../calculator/Form'
import { Answer } from '../calculator/Verdict'

const section = {
  ...investorSection,
  title: 'The investor',
  note: 'Made up, to show what the offer means. Change anything: it only changes this view, and the report if you approve from here.',
}

export function Outcome({ outcome, outdated, investor, onChange }) {
  const { data, error, refetch } = outcome
  if (error) return <LoadError error={error} onRetry={() => refetch()} />
  if (!data) return <Loading>Calculating…</Loading>
  // Problems with a term have its label. The others belong to an input of the form.
  const errors = Object.fromEntries(
    data.problems.filter(({ label }) => !label).map((problem) => [problem.field, problem]),
  )
  return (
    <div className="space-y-8">
      <div role="status" className="rounded-lg bg-navy px-5 py-4 text-white">
        {data.result ? <Answer result={data.result} /> : <NoResult problems={data.problems} />}
      </div>
      <Form sections={[section]} values={investor} errors={errors} onChange={onChange} />
      {data.result && (
        <div aria-busy={outdated} className={outdated ? 'opacity-60' : ''}>
          <Details result={data.result} showChecks={false} />
        </div>
      )}
    </div>
  )
}

export function NoResult({ problems }) {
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
        <p className="mt-1 text-sm">Some of the investor's values are missing or wrong.</p>
      )}
    </>
  )
}
