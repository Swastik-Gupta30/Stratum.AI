import { expect, test } from '@playwright/test'

const service = (id, message, ok = true) => ({ id, ok, message })
const working = [
  service('database', 'Connected.'),
  service('worker', 'Running.'),
  service('ai', 'Using test/model, checked by test/critic.'),
]

const asha = { id: 1, username: 'asha', name: 'Asha Rao', role: 'APPROVER' }

async function serve(page, { services = working, filings = [], user = asha } = {}) {
  await page.route('**/api/status', (route) =>
    route.fulfill({ json: { ok: services.every((s) => s.ok), services } }),
  )
  await page.route('**/api/filings', (route) => route.fulfill({ json: filings }))
  await page.route('**/api/session', (route) =>
    route.fulfill({ json: { user, accounts_exist: true } }),
  )
}

let consoleErrors
test.beforeEach(({ page }) => {
  consoleErrors = []
  page.on('console', (message) => message.type() === 'error' && consoleErrors.push(message.text()))
  page.on('pageerror', (error) => consoleErrors.push(error.message))
})

const filing = {
  id: '1',
  filename: 'offer.pdf',
  event_type: 'BUYBACK',
  company_name: null,
  status: 'FAILED',
  failure_reason: 'The PDF is empty.',
  page_count: 3,
  to_check: 0,
  created_at: '2025-11-14T06:00:00Z',
  updated_at: '2025-11-14T06:00:00Z',
}

test('the home page explains CAACE to a visitor', async ({ page }) => {
  await serve(page, { user: null })
  await page.goto('/')
  await expect(page.getByRole('heading', { level: 1 })).toContainText('See the proof for every number')
  await expect(page.getByRole('heading', { level: 3 })).toHaveText([
    '1. Agents read',
    '2. Code checks',
    '3. Agents doubt',
    '4. You decide',
  ])
  await expect(page.getByText('Upload a filing')).toHaveCount(0)
  await page.getByRole('link', { name: 'Open the calculator' }).click()
  await expect(page).toHaveURL(/\/calculator$/)
  await page.getByRole('link', { name: 'CAACE' }).click()
  await page.getByRole('main').getByRole('link', { name: 'Sign in' }).click()
  await expect(page.getByRole('heading', { name: 'Sign in' })).toBeVisible()
})

const several = [
  { ...filing, id: '1', company_name: 'Anvil Looms', status: 'COMPLETED' },
  { ...filing, id: '2', company_name: 'Birch Mills', status: 'IN_REVIEW', to_check: 2 },
  { ...filing, id: '3', company_name: 'Cedar Looms', status: 'CHECKING' },
  { ...filing, id: '4', company_name: 'Delta Mills', status: 'REJECTED' },
  { ...filing, id: '5', company_name: 'Elm Looms' },
].map((one) => ({ ...one, failure_reason: one.status === 'FAILED' ? one.failure_reason : null }))

test('the home page lists what waits for a person', async ({ page }) => {
  await serve(page, { filings: several })
  await page.goto('/')
  await expect(page.getByLabel('Upload a filing')).toBeAttached()
  const waiting = page.getByRole('region', { name: 'Needs attention' })
  await expect(waiting.getByRole('listitem')).toHaveText([/Birch Mills.*Ready/, /Elm Looms.*Failed/])
  await waiting.getByRole('link', { name: 'See all 2' }).click()
  await expect(page).toHaveURL(/\/filings\?show=attention$/)
  await expect(page.getByRole('row')).toHaveCount(3)
})

test('filings can be searched and filtered, and what needs a person comes first', async ({ page }) => {
  await serve(page, { filings: several })
  await page.goto('/filings')
  const names = () => page.getByRole('table').getByRole('link')
  await expect(names()).toHaveText(['Birch Mills', 'Elm Looms', 'Cedar Looms', 'Anvil Looms', 'Delta Mills'])
  await expect(page.getByRole('row', { name: /Birch/ })).toContainText('2 terms to check')
  const filter = page.getByRole('navigation', { name: 'Filter' }).getByRole('link')
  await expect(filter).toHaveText(['All 5', 'Needs attention 2', 'In progress 1', 'Completed 1', 'Rejected 1'])

  await page.getByRole('searchbox').fill('looms ')
  await expect(names()).toHaveText(['Elm Looms', 'Cedar Looms', 'Anvil Looms'])
  await filter.filter({ hasText: 'Completed' }).click()
  await expect(names()).toHaveText(['Anvil Looms'])
  await page.reload() // the address keeps both
  await expect(names()).toHaveText(['Anvil Looms'])
  await expect(page.getByRole('searchbox')).toHaveValue('looms ')

  await page.getByRole('searchbox').fill('nobody')
  await expect(page.getByText('No filing matches.')).toBeVisible()
  await page.getByRole('link', { name: 'Show all' }).click()
  await expect(names()).toHaveCount(5)
})

test('an empty filings page says what to do, with no warnings', async ({ page }) => {
  await serve(page)
  await page.goto('/filings')
  await expect(page.getByText('No filings yet')).toBeVisible()
  await expect(page.getByRole('alert')).toBeEmpty()

  await page.getByRole('link', { name: 'Status', exact: true }).click()
  await expect(page.getByRole('img', { name: 'Working' })).toHaveCount(3)
  expect(consoleErrors).toEqual([])
})

test('a wrong AI model is explained on every page', async ({ page }) => {
  const problem = 'Groq has no model named "nope". Check LLM_MODEL in .env.'
  await serve(page, { services: [...working.slice(0, 2), service('ai', problem, false)] })
  await page.goto('/filings')
  await expect(page.getByRole('alert')).toContainText(`AI provider: ${problem}`)
  await page.getByRole('link', { name: 'See details' }).click()
  await expect(page.getByRole('main')).toContainText(problem)
  await expect(page.getByRole('main').getByRole('img', { name: 'Problem' })).toHaveCount(1)
})

test('lists filings in plain words, with the reason for a failure', async ({ page }) => {
  await serve(page, { filings: [{ ...filing, event_type: 'OPEN_OFFER' }] })
  await page.goto('/filings')
  const row = page.getByRole('row').nth(1)
  for (const text of ['offer.pdf', 'Open offer', 'Failed', 'The PDF is empty.', '14 Nov 2025']) {
    await expect(row).toContainText(text)
  }
})

test('recovers after the server was unreachable', async ({ page }) => {
  await page.route('**/api/**', (route) => route.abort())
  await page.goto('/filings')
  await expect(page.getByRole('main')).toContainText("This page couldn't load")
  await expect(page.getByRole('alert')).toContainText("server isn't responding")

  await page.unroute('**/api/**')
  await serve(page)
  await page.getByRole('button', { name: 'Try again' }).click()
  await expect(page.getByText('No filings yet')).toBeVisible()
})

test('nothing is cut off sideways', async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 640 })
  const long = { ...several[4], company_name: 'y'.repeat(200), failure_reason: 'z'.repeat(200) }
  await serve(page, {
    services: working.map((s) => ({ ...s, ok: false, message: 'x'.repeat(300) })),
    filings: [...several, long],
  })
  for (const path of ['/', '/filings', '/status', '/no-such-page']) {
    await page.goto(path)
    await expect(page.getByRole('heading', { level: 1 })).toBeVisible()
    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
    )
    expect(overflow).toBe(0)
  }
})
