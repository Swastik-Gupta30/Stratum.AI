/** Every input, in the order shown. The names are those of `BuybackInput` in the backend. */
export const sections = [
  {
    title: 'Your shares',
    fields: [
      { name: 'shares_held', label: 'Shares held', kind: 'number' },
      { name: 'purchase_price', label: 'Purchase price (₹)', kind: 'number' },
      { name: 'purchase_date', label: 'Purchase date', kind: 'date' },
      { name: 'market_price', label: 'Market price now (₹)', kind: 'number' },
      {
        name: 'slab_percent',
        label: 'Income tax slab',
        kind: 'select',
        options: ['0', '5', '10', '15', '20', '25', '30'],
      },
      {
        name: 'long_term_gains_used',
        label: 'Other long-term gains (₹)',
        kind: 'number',
        hint: 'On shares, this tax year',
      },
      {
        name: 'extra_accepted_percent',
        label: 'Extra shares accepted (%)',
        kind: 'number',
        wide: true,
        hint: 'You can tender more than your entitlement. How much of that extra will the company take? Use 0 to be safe.',
      },
    ],
  },
  {
    title: 'The offer',
    fields: [
      { name: 'offer_price', label: 'Buyback price (₹)', kind: 'number' },
      {
        name: 'record_price',
        label: 'Record date price (₹)',
        kind: 'number',
        hint: 'Closing price that day',
      },
      {
        kind: 'ratio',
        label: 'Small shareholders',
        buys: { name: 'small_buys', label: 'Small shareholders: shares bought' },
        per: { name: 'small_per', label: 'Small shareholders: for every' },
      },
      {
        kind: 'ratio',
        label: 'Everyone else',
        buys: { name: 'general_buys', label: 'Everyone else: shares bought' },
        per: { name: 'general_per', label: 'Everyone else: for every' },
      },
    ],
  },
  {
    title: 'Offer dates and size',
    note: 'The payment date decides the tax. The rest are only for the SEBI checks and can be left empty.',
    fields: [
      { name: 'payment_date', label: 'Payment date', kind: 'date' },
      { name: 'record_date', label: 'Record date', kind: 'date', optional: true },
      { name: 'letter_date', label: 'Letter of offer sent', kind: 'date', optional: true },
      { name: 'open_date', label: 'Offer opens', kind: 'date', optional: true },
      { name: 'close_date', label: 'Offer closes', kind: 'date', optional: true },
      {
        name: 'size_percent',
        label: 'Buyback size (%)',
        kind: 'number',
        optional: true,
        hint: 'Of capital and free reserves',
      },
    ],
  },
]

/** What depends on the investor and not on the offer. */
export const investorSection = sections[0]

const inputs = sections
  .flatMap((section) => section.fields)
  .flatMap((field) => (field.kind === 'ratio' ? [field.buys, field.per] : [field]))

export const labelOf = Object.fromEntries(inputs.map(({ name, label }) => [name, label]))
export const empty = Object.fromEntries(inputs.map(({ name }) => [name, '']))

/** The offer is real, from Infosys's letter of offer of 18 November 2025. The investor isn't. */
export const infosys = {
  shares_held: '100',
  purchase_price: '1500',
  purchase_date: '2025-06-02',
  market_price: '1502.80',
  slab_percent: '30',
  long_term_gains_used: '0',
  extra_accepted_percent: '0',
  offer_price: '1800',
  record_price: '1502.80',
  small_buys: '2',
  small_per: '11',
  general_buys: '17',
  general_per: '706',
  payment_date: '2025-12-03',
  record_date: '2025-11-14',
  letter_date: '2025-11-18',
  open_date: '2025-11-20',
  close_date: '2025-11-26',
  size_percent: '24.31',
}

/** Leaves out empty inputs, so the server can name them, and accepts "₹1,800". */
export const toRequest = (values) =>
  Object.fromEntries(
    Object.entries(values)
      .map(([name, value]) => [name, value.replace(/[₹,\s]/g, '')])
      .filter(([, value]) => value !== ''),
  )
