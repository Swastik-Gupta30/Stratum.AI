import { useEffect, useMemo, useState } from 'react'
import { useBuyback } from '../api'
import { Details } from './calculator/Details'
import { empty, infosys, toRequest } from './calculator/fields'
import { Form } from './calculator/Form'
import { Verdict } from './calculator/Verdict'

/** The value once it has stopped changing, so typing "1800" asks the server once. */
function useSettled(value, milliseconds) {
  const [settled, setSettled] = useState(value)
  useEffect(() => {
    const timer = setTimeout(() => setSettled(value), milliseconds)
    return () => clearTimeout(timer)
  }, [value, milliseconds])
  return settled
}

export function Calculator() {
  const [values, setValues] = useState(infosys)
  const settled = useSettled(values, 250)
  const { data, error, isPlaceholderData, refetch } = useBuyback(
    useMemo(() => toRequest(settled), [settled]),
  )
  const outdated = values !== settled || isPlaceholderData

  return (
    <>
      <title>Buyback calculator · CAACE</title>
      <h1 className="text-3xl font-bold tracking-tight">Buyback calculator</h1>
      <p className="mt-2 mb-6 max-w-2xl text-muted">
        Should you tender your shares or sell them in the market? This starts with the Infosys
        buyback of 2025 and a made-up investor. Change anything.
      </p>
      <Verdict result={data} error={error} onRetry={() => refetch()} />
      <div className="mt-8 grid grid-cols-1 gap-x-10 gap-y-12 lg:grid-cols-[minmax(0,5fr)_minmax(0,6fr)]">
        <div>
          <Form
            values={values}
            errors={error?.fields ?? {}}
            onChange={(name, value) => setValues((old) => ({ ...old, [name]: value }))}
          />
          <div className="mt-8 flex flex-wrap gap-3">
            {[
              ['Clear all', empty],
              ['Use the Infosys example', infosys],
            ].map(([label, next]) => (
              <button
                key={label}
                type="button"
                onClick={() => setValues(next)}
                className="min-h-11 cursor-pointer rounded-md border border-control px-4 font-semibold"
              >
                {label}
              </button>
            ))}
          </div>
        </div>
        <div aria-busy={outdated} className={outdated ? 'opacity-60' : ''}>
          {data && !error && <Details result={data} />}
        </div>
      </div>
    </>
  )
}
