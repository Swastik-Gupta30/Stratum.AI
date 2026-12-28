import { expect, test } from '@playwright/test'

// These use the real API, so they also prove that both sides agree on every field name.
// Start it with `docker compose up -d --build --wait api`.

test.beforeEach(async ({ page }) => {
  await page.route('**/api/status', (route) => route.fulfill({ json: { ok: true, services: [] } }))
  await page.goto('/calculator')
  await expect(verdict(page)).toContainText('after tax')
})

const verdict = (page) => page.getByRole('main').getByRole('status')
const field = (page, label) => page.getByLabel(label)
const section = (page, heading) =>
  page.locator('section').filter({ has: page.getByRole('heading', { name: heading, level: 2 }) })
const row = (page, name) => page.getByRole('row').filter({ hasText: name })

async function clearOptional(page) {
  const optional = [
    'Record date (optional)',
    'Letter of offer sent',
    'Offer opens',
    'Offer closes',
    'Buyback size',
  ]
  for (const label of optional) await field(page, label).fill('')
}

test('shows the Infosys buyback without any setup', async ({ page }) => {
  await expect(verdict(page)).toContainText('Selling in the market leaves you ₹4,748.72 more')
  await expect(verdict(page)).toContainText('could save you ₹5,616.00')
  await expect(section(page, 'Shares accepted')).toContainText('18.18%')
  await expect(row(page, 'Left after tax')).toContainText(/₹22,291\.20\s*₹27,039\.92/)
  await expect(section(page, 'SEBI checks').getByRole('img', { name: 'Pass' })).toHaveCount(4)
  await expect(section(page, 'Tendering or selling')).toContainText('this offer has closed')

  await field(page, 'Shares held').fill('134')
  await expect(section(page, 'Shares accepted')).toContainText('2.41%')
  await expect(section(page, 'Shares accepted')).toContainText('general shareholder')
})

test('changing the payment date changes the tax rules, the tax and the reference', async ({
  page,
}) => {
  await clearOptional(page)
  const rules = section(page, 'Tax rules used')
  const link = rules.getByRole('link').first()
  for (const [bought, paid, title, tax, reference] of [
    ['2024-03-01', '2024-09-30', 'tax-free', /₹0\.00/, '10(34A)'],
    ['2024-03-01', '2024-10-01', 'taxed as a dividend', /₹9,720\.00/, '2(22)(f)'],
    ['2025-10-01', '2026-03-31', 'taxed as a dividend', /₹9,720\.00/, '2(22)(f)'],
    ['2025-10-01', '2026-04-01', 'taxed as capital gains', /₹1,080\.00/, 'Act 2025, sections 69'],
  ]) {
    await field(page, 'Purchase date').fill(bought)
    await field(page, 'Payment date').fill(paid)
    await expect(rules).toContainText(`Tendering: ${title}`)
    await expect(link).toContainText(reference)
    await expect(link).toHaveAttribute('href', /gov\.in/)
    await expect(row(page, 'Income tax').getByRole('cell').first()).toHaveText(tax)
  }
})

test('changing an input updates the result', async ({ page }) => {
  await field(page, 'Income tax slab').selectOption('0')
  await expect(verdict(page)).toContainText('Tendering leaves you ₹5,360.08 more')
  await field(page, 'Buyback price').fill('₹ 2,000')
  await expect(row(page, 'Amount received')).toContainText('₹36,000.00')
  await field(page, 'Extra shares accepted').fill('50')
  await expect(verdict(page)).toContainText('For 59 shares')
})

test('missing and impossible values are named, with no old result left behind', async ({ page }) => {
  await field(page, 'Market price now').fill('')
  await expect(verdict(page)).toContainText('No result yet')
  await expect(verdict(page)).toContainText('Market price now')
  await expect(field(page, 'Market price now')).toHaveAccessibleDescription('Needed for the result.')
  await expect(page.getByText('Shares accepted', { exact: true })).toHaveCount(0)

  await field(page, 'Market price now').fill('1502.80')
  await field(page, 'Offer opens').fill('2025-11-13')
  await expect(field(page, 'Offer opens')).toHaveAccessibleDescription(
    'This is before the record date.',
  )

  await page.getByRole('button', { name: 'Clear all' }).click()
  await expect(verdict(page)).toContainText('14 inputs still need a value')
  await page.getByRole('button', { name: 'Use the Infosys example' }).click()
  await expect(verdict(page)).toContainText('₹4,748.72 more')
})

test('broken and unchecked SEBI rules say why', async ({ page }) => {
  const checks = section(page, 'SEBI checks')
  await field(page, 'Offer closes').fill('2025-11-27')
  await expect(checks).toContainText('Fail. Open for 6 working days. It must be exactly 5.')
  await field(page, 'Letter of offer sent').fill('')
  await expect(checks).toContainText('Not checked. The letter of offer date is missing.')
  await expect(checks.getByRole('img', { name: 'Not checked' })).toHaveCount(1)
})

test('an open offer shows a yearly rate, and a tax change mid-offer shows a warning', async ({
  page,
}) => {
  const inIndia = (days) =>
    new Date(Date.now() + 5.5 * 3_600_000 + days * 86_400_000).toISOString().slice(0, 10)
  await clearOptional(page)
  await field(page, 'Offer closes').fill(inIndia(3))
  await field(page, 'Payment date').fill(inIndia(10))
  await expect(section(page, 'Tendering or selling')).toContainText(
    /Per year: [\d.]+%\. Simple rate over the 10 days/,
  )

  await field(page, 'Offer closes').fill('2026-03-31')
  await field(page, 'Payment date').fill('2026-04-06')
  await expect(page.getByText('The tax rules changed on 01 April 2026')).toBeVisible()
})

test('says so when the server stops answering, and recovers', async ({ page }) => {
  await page.route('**/api/calculator/**', (route) => route.abort())
  await field(page, 'Shares held').fill('50')
  await expect(verdict(page)).toContainText("server isn't responding")
  await page.unroute('**/api/calculator/**')
  await page.getByRole('button', { name: 'Try again' }).click()
  await expect(verdict(page)).toContainText('For 9 shares')
})

test('fits a narrow screen, with large amounts too', async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 640 })
  await field(page, 'Shares held').fill('99999999')
  await expect(section(page, 'Shares accepted')).toContainText('general shareholder')
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  )
  expect(overflow).toBe(0)
})
