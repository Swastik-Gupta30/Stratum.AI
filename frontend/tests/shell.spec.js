import { expect, test } from '@playwright/test'

const service = (id, message, ok = true) => ({ id, ok, message })
const working = [
  service('database', 'Connected.'),
  service('worker', 'Running.'),
  service('ai', 'Using test/model, checked by test/critic.'),
]

async function serve(page, { services = working, filings = [] } = {}) {
  await page.route('**/api/status', (route) =>
    route.fulfill({ json: { ok: services.every((s) => s.ok), services } }),
  )
  await page.route('**/api/filings', (route) => route.fulfill({ json: filings }))
  const user = { id: 1, username: 'asha', name: 'Asha Rao', role: 'APPROVER' }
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

test('opens on an empty filings page with no warnings', async ({ page }) => {
  await serve(page)
  await page.goto('/')
  await expect(page).toHaveURL(/\/filings$/)
  await expect(page.getByText('No filings yet')).toBeVisible()
  await expect(page.getByRole('alert')).toBeEmpty()

  await page.getByRole('link', { name: 'System status' }).click()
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
  const filing = {
    id: '1',
    filename: 'offer.pdf',
    event_type: 'OPEN_OFFER',
    company_name: null,
    status: 'FAILED',
    failure_reason: 'The PDF is empty.',
    created_at: '2025-11-14T06:00:00Z',
    updated_at: '2025-11-14T06:00:00Z',
  }
  await serve(page, { filings: [filing] })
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
  await serve(page, { services: working.map((s) => ({ ...s, ok: false, message: 'x'.repeat(300) })) })
  for (const path of ['/filings', '/status', '/no-such-page']) {
    await page.goto(path)
    await expect(page.getByRole('heading', { level: 1 })).toBeVisible()
    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
    )
    expect(overflow).toBe(0)
  }
})
