// These use the real API, worker and database, with a fake AI. See docker-compose.browser-test.yml.
import { expect, test } from '@playwright/test'
import { signIn } from './accounts.js'
import { backToDetails } from './filing.js'
import { filingPdf, letterPdf, printPdf } from './letter.js'

test.setTimeout(120_000)
const reading = { timeout: 90_000 } // the worker reads one filing at a time

/** The server keeps earlier files, so every run needs its own company. */
const unique = (kind, { project }) => `${project.name}${Date.now()} ${kind} Limited`

test.beforeEach(({ page }) => signIn(page, 'analyst'))

async function upload(page, buffer, name = 'letter.pdf') {
  await page.goto('/filings')
  await page
    .getByLabel('Upload a filing')
    .setInputFiles({ name, mimeType: 'application/pdf', buffer })
}

const term = (page, label) => 
  page.getByRole('listitem').filter({ has: page.getByText(label, { exact: true }) })

const openTerm = (page, label) => term(page, label).getByRole('button', { name: label }).first().click()

test('reads an uploaded filing and shows where each term is', async ({ page, browser }, info) => {
  const company = unique('Looms', info)
  await upload(page, await letterPdf(browser, company))
  await expect(page).toHaveURL(/\/filings\/[0-9a-f-]{36}$/)
  await expect(page.getByRole('heading', { name: 'Reading this filing' })).toBeVisible()

  // The page moves on by itself.
  await expect(page.getByRole('heading', { level: 1, name: company })).toBeVisible(reading)
  await expect(page.getByRole('list', { name: 'Terms' }).getByRole('listitem')).toHaveText([
    '12 verified',
    '1 needs check',
    '1 not found',
  ])
  await expect(page.getByText(/^Buyback · .*letter\.pdf · 3 pages · read in (\d+ min )?\d+ s$/)).toBeVisible()
  for (const [label, value] of [
    ['Buyback price', '₹640'],
    ['Shares to be bought', '12,50,000'],
    ['Total amount', '₹80 crore'],
    ['Record date', '9 Mar 2027'],
    ['Letter of offer sent', '11 Mar 2027'],
    ['Offer opens', '15 Mar 2027'],
    ['Offer closes', '19 Mar 2027'],
    ['Payment date', '30 Mar 2027'],
    ['Small shareholders', '4 for every 33'],
    ['Everyone else', '7 for every 250'],
    ['Promoters take part', 'No'],
  ]) {
    await expect(term(page, label).getByText(value, { exact: true })).toBeVisible()
    await expect(term(page, label)).toContainText('Verified')
  }

  await openTerm(page, 'Offer opens')
  const picture = page.getByRole('img', { name: 'Page 2 of letter.pdf' })
  const mark = page.getByRole('img', { name: 'Marked: March 15, 2027' })
  await expect(picture).toBeInViewport()
  await expect(mark).toBeInViewport()
  await backToDetails(page)
  await expect(term(page, 'Offer opens')).toContainText(
    '“Buyback Window Opening Date | March 15, 2027”',
  )

  // The mark is where the API says the words are. The API's own tests check those places.
  await openTerm(page, 'Offer opens')
  const filing = await (await page.request.get(page.url().replace('/filings/', '/api/filings/'))).json()
  const opens = filing.groups.flatMap((g) => g.terms).find((t) => t.name === 'open_date')
  const [left, top, right, bottom] = opens.value_boxes[0]
  const [sheet, box] = [await picture.boundingBox(), await mark.boundingBox()]
  expect((box.x - sheet.x) / sheet.width).toBeCloseTo(left, 2)
  expect((box.y - sheet.y) / sheet.height).toBeCloseTo(top, 2)
  expect(box.width / sheet.width).toBeCloseTo(right - left, 2)
  expect(box.height / sheet.height).toBeCloseTo(bottom - top, 2)

  // Other pages have no mark, and the same term can be opened again.
  await page.getByRole('button', { name: 'Next' }).click()
  await expect(page.getByRole('img', { name: 'Page 3 of letter.pdf' })).toBeVisible()
  await expect(mark).toHaveCount(0)
  await page.getByRole('textbox', { name: 'Page' }).fill('99')
  await page.keyboard.press('Enter')
  await expect(page.getByRole('img', { name: 'Page 3 of letter.pdf' })).toBeVisible()
  await backToDetails(page)
  await openTerm(page, 'Offer opens')
  await expect(mark).toBeInViewport()
  await page.getByRole('button', { name: 'Zoom in' }).click()
  await expect(mark).toBeInViewport({ ratio: 1 })
})

test('a made-up quote needs a check and is never shown as verified', async ({ page, browser }, info) => {
  await upload(page, await letterPdf(browser, unique('Looms', info)))
  const wrong = term(page, 'Share of capital and reserves')
  await expect(wrong).toContainText('Needs check', reading)
  await expect(wrong).toContainText("The AI's quote isn't in the filing.")
  await expect(wrong).toContainText('The AI wrote: “represents 9.27%')
  await expect(wrong).not.toContainText('Verified')
  await expect(wrong.getByRole('button')).toHaveText(['Edit', 'Search again']) // there is no page to open

  const missing = term(page, 'Price on the record date')
  await expect(missing).toContainText('Not found')
  await expect(missing).not.toContainText('₹')
})

test('a filing that contradicts itself needs a check, and both places can be seen', async ({ page, browser }, info) => {
  const row = 'settlement of bids on the Stock Exchange</td><td>March '
  const pdf = await filingPdf(browser, 'letter', unique('Looms', info), (html) => {
    expect(html).toContain(`${row}30`)
    return html.replace(`${row}30`, `${row}26`)
  })
  await upload(page, pdf)
  const paid = term(page, 'Payment date')
  await expect(paid).toContainText('Needs check', reading)
  await expect(paid).toContainText('30 Mar 2027')
  await expect(paid).toContainText(/The filing gives another value on page \d: “.*March 26, 2027”/)

  await paid.getByRole('button', { name: 'another value of Payment date' }).click()
  await expect(page.getByRole('img', { name: /^Marked: Last date of settlement.* March 26, 2027$/ })).toBeInViewport()
  await backToDetails(page)
  await openTerm(page, 'Payment date')
  await expect(page.getByRole('img', { name: 'Marked: March 30, 2027' })).toBeInViewport()
})

test('an AI failure shows its reason, and trying again works', async ({ page, browser }, info) => {
  const company = unique('Outage', info) // the fake AI refuses this name once
  await upload(page, await letterPdf(browser, company))
  await expect(page.getByRole('heading', { name: "This filing couldn't be read" })).toBeVisible(reading)
  await expect(page.getByText('Groq rejected the API key.')).toBeVisible()
  await page.getByRole('button', { name: 'Try again' }).click()
  await expect(page.getByText('12 verified')).toBeVisible(reading)

  await page.getByRole('link', { name: 'All filings' }).click()
  const row = page.getByRole('row').filter({ hasText: company })
  await expect(row).toContainText('Ready for review')
  await row.getByRole('link').click()
  await expect(page.getByRole('heading', { level: 1 })).toHaveText(company)
})

test('files that cannot be used are explained', async ({ page, browser }, info) => {
  const problem = page.getByRole('main').getByRole('alert')
  await upload(page, Buffer.from('PK a Word document'), 'offer.docx')
  await expect(problem).toHaveText("This isn't a PDF file.")

  await upload(page, Buffer.alloc(25 * 1024 * 1024 + 1), 'large.pdf')
  await expect(problem).toHaveText('This file is too large. The limit is 25 MB.')

  await upload(page, await printPdf(browser, '<svg width="300" height="300"><circle r="99" /></svg>'))
  await expect(problem).toContainText("Scanned documents aren't supported yet.")

  const letter = await letterPdf(browser, unique('Looms', info))
  await upload(page, letter)
  await expect(page).toHaveURL(/\/filings\/.+/)
  const first = page.url()
  await upload(page, letter, 'again.pdf')
  await expect(problem).toContainText('This file was already uploaded.')
  await problem.getByRole('link', { name: 'Open it' }).click()
  await expect(page).toHaveURL(first)
})

test('a filing fits a small screen', async ({ page, browser }, info) => {
  await page.setViewportSize({ width: 320, height: 640 })
  await upload(page, await letterPdf(browser, unique('Looms', info)))
  await expect(page.getByText('12 verified')).toBeVisible(reading)
  await openTerm(page, 'Payment date')
  await expect(page.getByRole('img', { name: 'Marked: March 30, 2027' })).toBeInViewport()
  await expect(term(page, 'Payment date')).toHaveCount(0)
  await backToDetails(page)
  await expect(term(page, 'Payment date')).toBeInViewport() // not back at the top
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  )
  expect(overflow).toBe(0)
})

test('the sample can be tried without a file, again and again', async ({ page }) => {
  await page.goto('/')
  await page.getByRole('group', { name: 'Samples' }).getByRole('button', { name: 'Buyback' }).click()
  await expect(page).toHaveURL(/\/filings\/.+/)
  const sample = page.url()
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('Banyan Looms Limited', reading)
  await page.goto('/filings')
  await page.getByRole('group', { name: 'Samples' }).getByRole('button', { name: 'Buyback' }).click()
  await expect(page).toHaveURL(sample)
})

test('an unknown filing is explained', async ({ page }) => {
  await page.goto('/filings/00000000-0000-0000-0000-000000000000')
  await expect(page.getByText("This filing doesn't exist.")).toBeVisible()
})
