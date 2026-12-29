// The other four types of filing, each from the upload to the report. These use the real API,
// worker and database, with a fake AI.
import { expect, test } from '@playwright/test'
import { signIn } from './accounts.js'
import { addFiling, correct, tab, term } from './filing.js'
import { filingPdf, kinds, printPdf } from './letter.js'

test.setTimeout(180_000)
const reading = { timeout: 120_000 } // the worker reads one filing at a time

/** Uploads the made-up filing of this type with the form, and leaves the type to CAACE. */
async function upload(page, browser, { project }, kind) {
  const company = kinds[kind].replace('Banyan', `${project.name}${Date.now()}`)
  await signIn(page, 'approver')
  await page.goto('/filings')
  await page.getByLabel('Upload a filing').setInputFiles({
    name: `${kind}.pdf`,
    mimeType: 'application/pdf',
    buffer: await filingPdf(browser, kind, company),
  })
  await expect(page).toHaveURL(/\/filings\/[0-9a-f-]{36}$/)
  await expect(page.getByRole('heading', { level: 1, name: company })).toBeVisible(reading)
  return { company, id: page.url().split('/').at(-1) }
}

async function expectTerms(page, values) {
  for (const [label, value] of Object.entries(values)) {
    await expect(term(page, label).getByText(value, { exact: true })).toBeVisible()
    await expect(term(page, label)).toContainText('Verified')
  }
}

const cell = (page, row, column) =>
  page.getByRole('row', { name: new RegExp(`^${row}`) }).getByRole('cell').nth(column)
const check = (page, title) => page.getByRole('listitem').filter({ hasText: title })

/** Approves with the button and returns the report. */
async function approve(page) {
  await page.getByRole('button', { name: 'Approve' }).click()
  await page.getByRole('dialog').getByRole('button', { name: 'Approve' }).click()
  const report = page.getByRole('article', { name: 'Report' })
  await expect(report).toBeVisible({ timeout: 60_000 })
  return report
}

test('an open offer', async ({ page, browser }, info) => {
  const { company, id } = await upload(page, browser, info, 'open-offer')
  await expect(page.getByText(/^Open offer · open-offer\.pdf/)).toBeVisible()
  await expectTerms(page, {
    'Target company': company,
    Acquirer: 'Neem Holdings Private Limited',
    'Offer price': '₹150',
    'Shares wanted': '26,00,000',
    'Share of all shares': '26%',
    'Identified date': '31 May 2027',
    'Offer opens': '14 Jun 2027',
    'Price agreed with the sellers': '₹145',
    '60-day average market price': '₹138.40',
  })
  // The schedule has a planned and a revised date, and the AI took the wrong one.
  await expect(term(page, 'Offer closes')).toContainText('Needs check')
  await correct(page, id, 'close_date', '2027-06-28')
  await page.reload()

  await tab(page, 'Outcome').click()
  await expect(page.getByLabel('Market price now (₹)')).toHaveValue('138.4')
  for (const [label, value] of [
    ['Shares held', '300'],
    ['Purchase price (₹)', '100'],
    ['Purchase date', '2027-01-04'],
    ['Market price now (₹)', '140'],
    ['Shares accepted (%)', '50'],
  ]) {
    await page.getByLabel(label).fill(value)
  }
  // Worked out by hand in backend/tests/test_events.py.
  await expect(page.getByText('Tendering leaves you ₹1,188.00 more after tax')).toBeVisible()
  await expect(cell(page, 'Left after tax', 0)).toHaveText('₹20,940.00')
  await expect(cell(page, 'Left after tax', 1)).toHaveText('₹19,752.00')
  await expect(page.getByText('Tendering and selling: taxed as capital gains')).toBeVisible()

  await tab(page, 'Checks').click()
  for (const title of ['26%', 'Identified date', '10 working days', 'Paid within', 'price']) {
    await expect(check(page, title).first()).toContainText('Pass')
  }
  await tab(page, 'Agents').click()
  await expect(page.getByText('Acquirer agent').first()).toBeVisible()

  const report = await approve(page)
  await expect(report).toContainText('Tendering leaves you ₹1,188.00 more after tax')
  await expect(report.getByRole('row', { name: /^Acquirer/ })).toContainText('Neem Holdings')
  await expect(report.getByText('Shares accepted', { exact: true }).first()).toBeVisible()
})

test('a rights issue', async ({ page, browser }, info) => {
  await upload(page, browser, info, 'rights-issue')
  await expectTerms(page, {
    'Issue price': '₹80',
    'New shares': '25,00,000',
    'Total amount': '₹20 crore',
    'Last day to sell the rights': '23 Jun 2027',
    'Rights entitlement': '1 for every 4',
  })

  // The filing has no market price, so there is no result until someone enters one.
  await tab(page, 'Outcome').click()
  await expect(page.getByText('Enter for the investor: Market price now (₹).')).toBeVisible()
  await page.getByLabel('Shares held').fill('400')
  await page.getByLabel('Market price now (₹)').fill('100')
  await expect(page.getByText('Doing nothing loses ₹1,600.00 in value')).toBeVisible()
  await expect(cell(page, 'You pay', 0)).toHaveText('₹8,000.00')
  await expect(cell(page, 'You get for the rights', 1)).toHaveText('₹1,600.00')
  await expect(cell(page, 'Change against before', 2)).toHaveText('−₹1,600.00')
  await page.getByLabel('Market price of one right (₹)').fill('12')
  await expect(cell(page, 'You get for the rights', 1)).toHaveText('₹1,200.00')

  await tab(page, 'Checks').click()
  await expect(page.getByText(/^Pass\./)).toHaveCount(2)
  const report = await approve(page)
  await expect(report).toContainText('Doing nothing loses ₹1,600.00 in value')
  await expect(report).toContainText('Market price of one right')
})

test('a merger', async ({ page, browser }, info) => {
  const { company } = await upload(page, browser, info, 'merger')
  await expectTerms(page, {
    'Company that is absorbed': company,
    'Company that takes over': 'Neem Power Limited',
    'Appointed date': '1 Apr 2027',
    'New shares': '15 for every 100',
  })
  await expect(term(page, 'Record date')).toContainText('Not found')

  await tab(page, 'Outcome').click()
  await expect(page.getByText('The holding brings 15 new shares')).toBeVisible()
  await expect(page.getByText(/Enter both market prices/)).toBeVisible()
  await page.getByLabel('Its market price now (₹)').fill('60')
  await page.getByLabel('Price of the other company (₹)').fill('420')
  await expect(
    page.getByText('The holding brings 15 new shares, worth ₹300.00 more than before'),
  ).toBeVisible()
  await tab(page, 'Checks').click()
  await expect(page.getByText('CAACE has no checks for this type of filing.')).toBeVisible()
  await expect(await approve(page)).toContainText('worth ₹300.00 more than before')
})

test('a demerger', async ({ page, browser }, info) => {
  const { company } = await upload(page, browser, info, 'demerger')
  await expectTerms(page, {
    'Company that splits': company,
    'Company that gets the business': 'Neem Packaging Limited',
    'Record date': '11 Jun 2027',
    'New shares': '1 for every 5',
  })
  await tab(page, 'Outcome').click()
  await expect(page.getByText('The holding brings 20 new shares')).toBeVisible()
  // No price can be entered, because the new shares have none yet.
  await expect(page.getByText(/no market price until they are listed/)).toBeVisible()
  await expect(page.getByLabel(/price/i)).toHaveCount(0)
  await expect(await approve(page)).toContainText('The holding brings 20 new shares')
})

test('a ratio of any size can be typed', async ({ page, browser }, info) => {
  const { url } = await addFiling(page, browser, info, '', 'rights-issue')
  await page.goto(url)
  await page.getByRole('button', { name: 'Edit Rights entitlement' }).click()
  const form = page.getByRole('form', { name: 'Edit Rights entitlement' })
  await form.getByLabel('New shares').fill('3.5')
  await form.getByLabel('Shares held').fill('2')
  await form.getByLabel('Reason').fill('Changed by an addendum')
  await form.getByRole('button', { name: 'Save' }).click()
  await expect(term(page, 'Rights entitlement')).toContainText('3.5 for every 2')
})

test('the type can be chosen, and CAACE asks when it is unclear', async ({ page, browser }, info) => {
  await signIn(page, 'analyst')
  await page.goto('/filings')
  const send = async (buffer) =>
    page
      .getByLabel('Upload a filing')
      .setInputFiles({ name: 'filing.pdf', mimeType: 'application/pdf', buffer })

  const text = `<p>${info.project.name} ${Date.now()} ${'The annual general meeting of the company takes place in July. '.repeat(20)}</p>`
  const unclear = await printPdf(browser, text)
  await send(unclear)
  await expect(page.getByText(/can't tell what kind/)).toBeVisible()
  await expect(page).toHaveURL(/\/filings$/)

  await page.getByLabel('Type', { exact: true }).selectOption('Merger')
  await send(unclear)
  await expect(page).toHaveURL(/\/filings\/[0-9a-f-]{36}$/)
  await expect(page.getByText(/CAACE read this as: Merger/)).toBeVisible(reading)
})

test('there is a sample of every type', async ({ page }) => {
  await signIn(page, 'analyst')
  for (const name of ['Open offer', 'Rights issue', 'Merger', 'Demerger']) {
    await page.goto('/filings')
    await page.getByRole('group', { name: 'Samples' }).getByRole('button', { name, exact: true }).click()
    await expect(page).toHaveURL(/\/filings\/.+/)
    await expect(page.getByText(new RegExp(`^${name} · `))).toBeVisible()
  }
})
