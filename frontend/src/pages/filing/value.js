// Values arrive as text and stay text: turning them into a JavaScript number could change them.
const number = new Intl.NumberFormat('en-IN')
const currency = new Intl.NumberFormat('en-IN', {
  style: 'currency',
  currency: 'INR',
  trailingZeroDisplay: 'stripIfInteger',
})
const day = new Intl.DateTimeFormat('en-IN', {
  day: 'numeric',
  month: 'short',
  year: 'numeric',
  timeZone: 'UTC',
})

/** From 1 crore up, the exact amount in crore: "649980000" becomes "₹64.998 crore". */
function money(value) {
  if (!/^\d{8,}$/.test(value)) return currency.format(value)
  const rest = value.slice(-7).replace(/0+$/, '')
  return `₹${number.format(value.slice(0, -7))}${rest && `.${rest}`} crore`
}

const formats = {
  name: (value) => value,
  money,
  count: (value) => number.format(value),
  percent: (value) => `${value}%`,
  date: (value) => day.format(new Date(value)),
  ratio: (value) => value.split('/').map(number.format).join(' for every '),
  yes_no: (value) => (value === 'yes' ? 'Yes' : 'No'),
}

/** What to show for a term, or null if nothing was found. */
export const display = (term) =>
  term.value === null ? term.written : formats[term.kind](term.value)
