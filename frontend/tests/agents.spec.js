// These use the real API, worker and database, with a fake AI. See docker-compose.browser-test.yml.
import { expect, test } from '@playwright/test'
import { signIn } from './accounts.js'
import { addFiling, correct, settle, tab, term } from './filing.js'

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
