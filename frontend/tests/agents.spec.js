// These use the real API, worker and database, with a fake AI. See docker-compose.browser-test.yml.
import { expect, test } from '@playwright/test'
import { signIn } from './accounts.js'
import { addFiling, correct, settle, tab, term } from './filing.js'
import { letterPdf } from './letter.js'

test.setTimeout(120_000)

test('the supervisor sends an agent back, and it finds the value', async ({ page, browser }, info) => {
  const { url } = await addFiling(page, browser, info, '-Second') // see fake_groq.py
  await page.goto(url)
  const size = term(page, 'Share of capital and reserves')
  await expect(size).toContainText('9.72%')
  await expect(size).toContainText('Verified')

  await tab(page, 'Agents').click()
  const first = page.getByRole('region', { name: 'First reading' })
  await expect(first).toContainText('Critic')
  await expect(first).toContainText('Not proven: Share of capital and reserves.')
  const second = page.getByRole('region', { name: 'Second look' })
  await expect(second.getByRole('listitem').first()).toContainText(
    'Share of capital and reserves. Look again: Look near “represents”.',
  )
  await expect(second).toContainText('Searched for “free reserves standalone”')
  await expect(second).toContainText('Opened page 1.')
  await expect(second).toContainText('Share of capital and reserves: proven on page 1.')
})

test('a doubt of the critic is shown, and a person settles it', async ({ page, browser }, info) => {
  const { url } = await addFiling(page, browser, info, '-Doubt')
  await page.goto(url)
  const record = term(page, 'Record date')
  await expect(record).toContainText('Needs check')
  await expect(record).toContainText('The critic doubts this: This is another date.')
  await expect(record).toContainText('9 Mar 2027') // what the AI read stays visible

  await page.getByRole('button', { name: 'Edit Record date' }).click()
  const form = page.getByRole('form', { name: 'Edit Record date' })
  await form.getByLabel('Correct value').fill('2027-03-09')
  await form.getByLabel('Reason').fill('The table names it')
  await form.getByRole('button', { name: 'Save' }).click()
  await expect(form).toHaveCount(0)
  await expect(record).toContainText('Corrected')
})

test('an approved correction becomes a lesson that an approver can remove', async ({ page, browser }, info) => {
  const { id, url, company } = await addFiling(page, browser, info)
  await settle(page, id)
  await correct(page, id, 'record_price', '512.35', 'The closing price 512.35 is on page 3')
  const lessons = page.getByRole('listitem').filter({ hasText: company })

  await signIn(page, 'approver')
  await page.goto('/lessons')
  await expect(page.getByRole('heading', { name: 'Lessons' })).toBeVisible()
  await expect(page.getByText('Loading lessons…')).toHaveCount(0)
  await expect(lessons).toHaveCount(0) // not before the approval

  await page.goto(url)
  await page.getByRole('button', { name: 'Approve' }).click()
  await page.getByRole('dialog').getByRole('button', { name: 'Approve' }).click()
  await expect(page.getByRole('article', { name: 'Report' })).toBeVisible({ timeout: 60_000 })
  await tab(page, 'Agents').click()
  await expect(page.getByRole('region', { name: 'After the approval' })).toContainText(
    'Remembered 2 corrections for later filings.',
  )

  await page.getByRole('link', { name: 'Lessons' }).click()
  await expect(lessons).toHaveCount(2)
  const price = lessons.filter({ hasText: 'Price on the record date' })
  await expect(price).toContainText('The AI found nothing.')
  await expect(price).toContainText('“The closing price # is on page #”')
  await expect(price).toContainText('the closing price on NSE')
  await expect(price).not.toContainText('512')

  await signIn(page, 'analyst')
  await page.reload()
  await expect(lessons).toHaveCount(2)
  await expect(page.getByRole('button', { name: /^Remove/ })).toHaveCount(0)

  await signIn(page, 'approver')
  await page.reload()
  await price.getByRole('button').click()
  const dialog = page.getByRole('dialog', { name: 'Remove this lesson?' })
  await dialog.getByRole('button', { name: 'Cancel' }).click()
  await expect(lessons).toHaveCount(2)
  await price.getByRole('button').click()
  await dialog.getByRole('button', { name: 'Remove' }).click()
  await expect(lessons).toHaveCount(1)
  await page.reload()
  await expect(lessons).toHaveCount(1)
})

const agent = (page, name) =>
  page.getByRole('list', { name: 'Agents' }).getByRole('listitem').filter({ hasText: name }).last()

test('the agents can be watched while they read a filing', async ({ page, browser }, info) => {
  const company = `${info.project.name}${Date.now()}-Slow Looms Limited` // see fake_groq.py
  await signIn(page, 'analyst')
  await page.goto('/filings')
  await page.getByLabel('Upload a filing').setInputFiles({
    name: 'letter.pdf',
    mimeType: 'application/pdf',
    buffer: await letterPdf(browser, company),
  })
  await expect(page.getByRole('heading', { name: 'Reading this filing' })).toBeVisible()
  await expect(agent(page, 'Person')).toContainText('Waiting')

  // Other tests share the worker, so this filing may have to wait for its turn.
  await expect(agent(page, 'Critic')).toContainText('Working', { timeout: 90_000 })
  await expect(page.getByText('Working now: Critic')).toBeVisible()
  await expect(agent(page, 'Price agent')).toContainText('Done')
  await expect(agent(page, 'Supervisor')).toContainText('Waiting')
  const log = page.getByRole('region', { name: 'First reading' })
  await expect(log).toContainText('Read 3 pages and cut them into')
  await expect(log).toContainText('Not proven: Share of capital and reserves.')

  await expect(page.getByRole('heading', { level: 1, name: company })).toBeVisible({
    timeout: 60_000,
  })
  await tab(page, 'Agents').click()
  for (const name of ['PDF reader', 'Dates agent', 'Critic', 'Supervisor']) {
    await expect(agent(page, name)).toContainText('Done')
  }
  await expect(agent(page, 'Person')).toContainText('Your team decides')
  await expect(agent(page, 'Report writer')).toContainText('Waiting')
})

test('a hint sends an agent back, and it finds the value', async ({ page, browser }, info) => {
  const { url } = await addFiling(page, browser, info, '-Slow')
  await page.goto(url)
  const price = term(page, 'Price on the record date')
  await expect(price).toContainText('Not found')
  await price.getByRole('button', { name: 'Search again for Price on the record date' }).click()
  const form = page.getByRole('form', { name: 'Search again for Price on the record date' })
  await form.getByLabel('Hint for the agent').fill('The closing price is on page 3')
  await form.getByRole('button', { name: 'Search again' }).click()

  // Nobody can change the filing meanwhile, and everybody can see why.
  await expect(form).toHaveCount(0)
  await expect(price.getByRole('status')).toContainText(/is working…|Waiting to start…/)
  await expect(page.getByText(/· Searching again$/)).toBeVisible()
  await expect(page.getByRole('button', { name: /^Edit/ })).toHaveCount(0)

  await expect(price).toContainText('₹512.35', { timeout: 60_000 })
  await expect(price).toContainText('Verified')
  await expect(price.getByRole('status')).toHaveText(
    'Searched again. The agent found it, proven on page 3.',
  )
  await expect(page.getByRole('button', { name: 'Edit Price on the record date' })).toBeVisible()

  await tab(page, 'Agents').click()
  const search = page.getByRole('region', { name: 'Search again: Price on the record date' })
  await expect(search).toContainText('Test Analyst: “The closing price is on page 3”')
  await expect(search).toContainText('Entitlement agent')
  await expect(search).toContainText('Price on the record date: proven on page 3.')
  await expect(search).toContainText('Agreed with this quote.')
  await tab(page, 'History').click()
  const history = page.getByRole('list', { name: 'History' }).getByRole('listitem')
  await expect(history.nth(0)).toContainText('CAACE finished the search for Price on the record date')
  await expect(history.nth(1)).toContainText('sent an agent to search again for Price on the record date')
})

test('a search that finds nothing takes nothing away', async ({ page, browser }, info) => {
  const { url } = await addFiling(page, browser, info)
  await page.goto(url)
  const price = term(page, 'Buyback price')
  await expect(price.getByRole('button', { name: /^Search again/ })).toHaveCount(0) // it's verified
  await price.getByRole('button', { name: 'Edit Buyback price' }).click()
  await page.getByRole('button', { name: 'Let the agent search again instead' }).click()
  const form = page.getByRole('form', { name: 'Search again for Buyback price' })
  await form.getByLabel('Hint for the agent').fill('   ')
  await form.getByRole('button', { name: 'Search again' }).click()
  await expect(form.getByRole('alert')).toHaveText(
    'Give a hint, such as a page or words to look for.',
  )
  await form.getByLabel('Hint for the agent').fill('See the cover')
  await form.getByRole('button', { name: 'Search again' }).click()
  await expect(price.getByRole('status')).toHaveText(
    'Searched again. The agent found nothing, so nothing changed.',
    { timeout: 60_000 },
  )
  await expect(price).toContainText('₹640')
  await expect(price).toContainText('Verified')
})
