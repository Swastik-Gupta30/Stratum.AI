// Amounts arrive as text and stay text: turning them into a JavaScript number could change them.
const currency = new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR' })
const number = new Intl.NumberFormat('en-IN')
const day = new Intl.DateTimeFormat('en-IN', {
  day: 'numeric',
  month: 'short',
  year: 'numeric',
  timeZone: 'UTC',
})

export const rupees = (amount) => currency.format(amount)
export const whole = (count) => number.format(count)
export const percent = (value) => `${value.replace(/(\.\d*?)0+$/, '$1').replace(/\.$/, '')}%`
export const date = (iso) => day.format(new Date(iso))
export const isNegative = (amount) => amount.startsWith('-')
export const isZero = (amount) => /^-?0(\.0*)?$/.test(amount)
/** "₹3,600.00 more", "₹3,600.00 less" or "the same" */
export const difference = (amount) =>
  isZero(amount)
    ? 'the same'
    : `${rupees(withoutSign(amount))} ${isNegative(amount) ? 'less' : 'more'}`
export const withoutSign = (amount) => amount.replace(/^-/, '')
