// Every screen in light and dark: no accessibility errors that a program can find, and nothing
// in the browser's console. These use the real API, worker and database, with a fake AI.
import AxeBuilder from '@axe-core/playwright'
import { expect, test } from '@playwright/test'
import { signIn } from './accounts.js'
import { addFiling, correct, settle, tab } from './filing.js'

test.setTimeout(180_000)

let problems
test.beforeEach(({ page }) => {
  problems = []
  page.on('console', (message) => {
    if (['error', 'warning'].includes(message.type())) problems.push(message.text())
  })
  page.on('pageerror', (error) => problems.push(error.message))
})
test.afterEach(() => expect(problems).toEqual([]))

async function check(page, name) {
  for (const colorScheme of ['light', 'dark']) {
    await page.emulateMedia({ colorScheme })
    const { violations } = await new AxeBuilder({ page }).analyze()
    const found = violations.map(({ id, nodes }) => `${id}: ${nodes.map((n) => n.html).join(' ')}`)
    expect(found, `${name}, ${colorScheme}`).toEqual([])
  }
}

test('the pages around the filings', async ({ page }) => {
  for (const [path, heading] of [
    ['/', /See the proof/],
    ['/filings', 'Sign in'],
    ['/calculator', 'Buyback calculator'],
    ['/accuracy', 'Accuracy'],
    ['/status', 'System status'],
    ['/no-such-page', /./],
  ]) {
    await page.goto(path)
    await expect(page.getByRole('heading', { level: 1, name: heading })).toBeVisible()
    await expect(page.getByText(/^Loading/)).toHaveCount(0)
    if (path === '/calculator') await expect(page.getByText(/after tax/).first()).toBeVisible()
    await check(page, path)
  }
})

test('a filing from the review to the report', async ({ page, browser }, info) => {
  const { id, url } = await addFiling(page, browser, info)
  await signIn(page, 'approver')
  for (const path of ['/', '/filings', '/lessons']) {
    await page.goto(path)
    await expect(page.getByText(/^Loading/)).toHaveCount(0)
    await check(page, `${path}, signed in`)
  }

  await page.goto(url)
  await page.getByRole('button', { name: 'Edit Share of capital and reserves' }).click()
  await check(page, 'edit form')
  await page.getByRole('button', { name: 'Search again for Price on the record date' }).click()
  await check(page, 'search form')
  await page.getByRole('button', { name: 'Reject' }).click()
  await check(page, 'dialog')
  await page.keyboard.press('Escape')

  await settle(page, id)
  await page.request.post(`/api/filings/${id}/questions`, {
    data: { question: 'Will the promoters take part?' },
  })
  await page.reload()
  await page.getByRole('button', { name: /^Buyback price/ }).click()
  await expect(page.getByRole('img', { name: /^Marked/ }).first()).toBeVisible()
  await check(page, 'marked page')
  await page.goto(`${url}?view=ask`)
  await expect(page.getByRole('button', { name: /^No, the promoters/ })).toBeVisible({
    timeout: 60_000,
  })
  await check(page, 'ask')
  await correct(page, id, 'close_date', '2027-03-24') // a check fails now, so the auditor can go
  await page.goto(`${url}?view=checks`)
  await page.getByRole('button', { name: /^Ask the auditor/ }).click()
  await expect(page.getByText("From SEBI's text")).toBeVisible({ timeout: 60_000 })
  for (const view of ['Outcome', 'Checks', 'Agents', 'History']) {
    await tab(page, view).click()
    await expect(page.getByText('Calculating…')).toHaveCount(0)
    await check(page, view)
  }

  await page.getByRole('button', { name: 'Approve' }).click()
  await page.getByRole('dialog').getByRole('button', { name: 'Approve' }).click()
  await expect(page.getByRole('article', { name: 'Report' })).toBeVisible({ timeout: 60_000 })
  await check(page, 'report')
})

test('the outcome of the other types of filing', async ({ page, browser }, info) => {
  const inputs = {
    'open-offer': [['Market price now (₹)', '140']],
    'rights-issue': [['Market price now (₹)', '100']],
    merger: [
      ['Its market price now (₹)', '60'],
      ['Price of the other company (₹)', '420'],
    ],
    demerger: [],
  }
  const results = {
    'open-offer': /^Tendering leaves you ₹1,000\.00 more/,
    'rights-issue': /^Doing nothing loses ₹400\.00/,
    merger: /worth ₹300\.00 more than before$/,
    demerger: /^The holding brings 20 new shares$/,
  }
  for (const [kind, values] of Object.entries(inputs)) {
    const { id, url } = await addFiling(page, browser, info, '', kind)
    if (kind === 'open-offer') await correct(page, id, 'close_date', '2027-06-28')
    await page.goto(`${url}?view=outcome`)
    for (const [label, value] of values) await page.getByLabel(label).fill(value)
    // The old result is faded until the new one is there.
    await expect(page.getByText(results[kind])).toBeVisible()
    await expect(page.locator('[aria-busy=true]')).toHaveCount(0)
    await check(page, `${kind}, outcome`)
  }
})
