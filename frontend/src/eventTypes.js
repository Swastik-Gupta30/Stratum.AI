import { investorSection } from './pages/calculator/fields'

const sharesHeld = { name: 'shares_held', label: 'Shares held', kind: 'number' }
const investorOf = Object.fromEntries(investorSection.fields.map((field) => [field.name, field]))

/**
 * What differs between the types of filing. The ids are those of `EVENTS` in
 * backend/caace/fields.py, and `investor` has the names of `InvestorField` in review.py.
 */
export const eventTypes = {
  BUYBACK: {
    name: 'Buyback',
    sample: 'sample-letter.pdf',
    investor: investorSection.fields,
  },
  OPEN_OFFER: {
    name: 'Open offer',
    sample: 'sample-open-offer.pdf',
    lastAgent: 'Acquirer agent',
    investor: [
      sharesHeld,
      investorOf.purchase_price,
      investorOf.purchase_date,
      {
        ...investorOf.market_price,
        hint: 'Starts as the 60-day average in the filing, if there is one. Enter today’s price.',
      },
      investorOf.long_term_gains_used,
      {
        name: 'accepted_percent',
        label: 'Shares accepted (%)',
        kind: 'number',
        hint: 'Less than 100 if more shares are tendered than the acquirer wants. Nobody knows before the offer closes.',
      },
    ],
  },
  RIGHTS_ISSUE: {
    name: 'Rights issue',
    sample: 'sample-rights-issue.pdf',
    investor: [
      sharesHeld,
      {
        ...investorOf.market_price,
        hint: 'Before the first trading day without the right',
      },
      {
        name: 'right_price',
        label: 'Market price of one right (₹)',
        kind: 'number',
        optional: true,
        wide: true,
        hint: 'Rights are traded for a few days. Without a price, CAACE uses their value in theory.',
      },
    ],
  },
  MERGER: {
    name: 'Merger',
    sample: 'sample-merger.pdf',
    investor: [
      { ...sharesHeld, label: 'Shares held in the absorbed company', wide: true },
      {
        name: 'market_price',
        label: 'Its market price now (₹)',
        kind: 'number',
        optional: true,
      },
      {
        name: 'new_price',
        label: 'Price of the other company (₹)',
        kind: 'number',
        optional: true,
      },
    ],
  },
  DEMERGER: {
    name: 'Demerger',
    sample: 'sample-demerger.pdf',
    investor: [{ ...sharesHeld, label: 'Shares held in the company that splits', wide: true }],
  },
}
