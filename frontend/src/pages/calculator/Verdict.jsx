import { labelOf } from './fields'
import { isNegative, isZero, rupees, whole, withoutSign } from './format'

/** The answer in one sentence. Stays in view while the inputs change. */
export function Verdict({ result, error, onRetry }) {
  return (
    <div
      role="status"
      className="sticky top-0 z-10 -mx-4 bg-navy px-4 py-4 text-white md:mx-0 md:rounded-lg md:border md:border-white/15 md:px-6"
    >
      {error ? <Problem error={error} onRetry={onRetry} /> : <Answer result={result} />}
    </div>
  )
}

function Problem({ error, onRetry }) {
  if (error.fields) {
    const names = Object.keys(error.fields).map((name) => labelOf[name] ?? name)
    return (
      <>
        <p className="text-lg font-bold">No result yet</p>
        <p className="mt-1 text-sm">
          {names.length > 4
            ? `${names.length} inputs still need a value.`
            : `Check: ${names.join(', ')}.`}
        </p>
      </>
    )
  }
  return (
    <div className="flex flex-wrap items-center justify-between gap-3">
      <div>
        <p className="text-lg font-bold">No result</p>
        <p className="mt-1 text-sm">{error.message}</p>
      </div>
      <button
        type="button"
        onClick={onRetry}
        className="min-h-11 cursor-pointer rounded-md bg-white px-4 font-semibold text-black"
      >
        Try again
      </button>
    </div>
  )
}

export function Answer({ result }) {
  if (!result) return <p>Calculating…</p>
  const { tender, sell, gain_after_tax: gain, accepted_shares: accepted } = result
  if (accepted === 0) {
    return (
      <>
        <p className="text-lg font-bold">None of your shares would be accepted</p>
        <p className="mt-1 text-sm">
          Your entitlement is less than one share. You can still tender extra shares.
        </p>
      </>
    )
  }
  const count = `${whole(accepted)} ${accepted === 1 ? 'share' : 'shares'}`
  return (
    <>
      <p className="text-lg leading-snug font-bold md:text-xl">
        {isZero(gain)
          ? 'Both choices leave you with the same amount after tax'
          : `${isNegative(gain) ? 'Selling in the market' : 'Tendering'} leaves you ${rupees(withoutSign(gain))} more after tax`}
      </p>
      <p className="mt-1 text-sm">
        For {count}: tendering {rupees(tender.after_tax)}, selling {rupees(sell.after_tax)}.
      </p>
      {!isZero(tender.capital_loss_could_save) && (
        <p className="mt-1 text-sm">
          Not counted: tendering also gives you a capital loss. It could save you{' '}
          {rupees(tender.capital_loss_could_save)} of tax on gains from other listed shares.
        </p>
      )}
    </>
  )
}
