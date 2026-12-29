// These use the real API, worker and database, with a fake AI. See docker-compose.browser-test.yml.
import { readFile } from 'node:fs/promises'
import { expect, test } from '@playwright/test'
import { password, signIn } from './accounts.js'
import { addFiling, correct, settle, tab, term } from './filing.js'

test.setTimeout(120_000)

const effect = (page) => page.getByRole('status', { name: 'Effect of the correction' })

async function openCorrection(page, label) {
  await page.getByRole('button', { name: `Edit ${label}` }).click()
  return page.getByRole('form', { name: `Edit ${label}` })
}

test('signing in and out', async ({ page }) => {
  await page.goto('/filings')
  await expect(page.getByRole('heading', { name: 'Sign in' })).toBeVisible()
  await page.getByLabel('Username').fill('approver')
  await page.getByLabel('Password').fill('not the password')
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.getByText('The username or the password is wrong.')).toBeVisible()

  await page.getByLabel('Password').fill(password)
  await page.keyboard.press('Enter')
  await expect(page.getByRole('heading', { name: 'Filings' })).toBeVisible()
  await expect(page.getByRole('banner')).toContainText('Test Approver')
  await page.reload()
  await expect(page.getByRole('heading', { name: 'Filings' })).toBeVisible()

  await page.getByRole('button', { name: 'Sign out' }).click()
  await expect(page.getByRole('heading', { name: 'Sign in' })).toBeVisible()
  await page.getByRole('link', { name: 'Calculator' }).click() // needs no account
  await expect(page.getByRole('heading', { name: 'Buyback calculator' })).toBeVisible()
})

test('a session that ended leads to the sign-in form', async ({ page }) => {
  await signIn(page, 'viewer')
  await page.goto('/calculator')
  await expect(page.getByRole('banner')).toContainText('Test Viewer')
  await page.context().clearCookies()
  await page.getByRole('link', { name: 'Filings', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Sign in' })).toBeVisible()
})

test('a correction changes the outcome and survives a refresh', async ({ page, browser }, info) => {
  const { id, url } = await addFiling(page, browser, info)
  await settle(page, id)
  await page.goto(`${url}?view=outcome`)
  // 100 shares: 12 accepted (4 for every 33). Bought and sold at 500, the price on the record date.
  // Tendering: 12 x 640 = 7,680, and the long-term gain of 1,680 is under the tax-free limit.
  const answer = page.getByRole('status').filter({ hasText: 'after tax' })
  await expect(answer).toContainText('Tendering leaves you ₹1,680.00 more after tax')
  await expect(page.getByRole('row', { name: /^Amount received/ })).toContainText('₹7,680.00')

  await tab(page, 'Terms').click()
  const form = await openCorrection(page, 'Buyback price')
  await form.getByLabel('Correct value').fill('about 700')
  await form.getByLabel('Reason').fill('The price was raised')
  await form.getByRole('button', { name: 'Save' }).click()
  await expect(form.getByRole('alert')).toHaveText(/^Type one amount in rupees/)
  await form.getByLabel('Correct value').fill('₹700')
  await form.getByRole('button', { name: 'Save' }).click()

  // 12 x 60 = 720 more.
  await expect(form).toHaveCount(0)
  await expect(effect(page).getByRole('row', { name: /^Tendering brings, after tax/ })).toHaveText(
    /₹1,680\.00 more\s*₹2,400\.00 more/,
  )
  await expect(effect(page)).not.toContainText('Shares accepted') // didn't change
  await expect(effect(page)).toBeInViewport()
  await page.reload()
  await expect(term(page, 'Buyback price')).toContainText('₹700')
  await expect(term(page, 'Buyback price')).toContainText('Corrected')
  await expect(term(page, 'Buyback price')).toContainText('Test Analyst: The price was raised')
  await tab(page, 'Outcome').click()
  await expect(answer).toContainText('Tendering leaves you ₹2,400.00 more after tax')

  // The investor can be changed too.
  await page.getByLabel('Market price now').fill('800')
  await expect(answer).toContainText('Selling in the market leaves you ₹1,200.00 more after tax')
  await page.getByLabel('Shares held').fill('')
  await expect(page.getByText("Enter for the investor: Shares held.")).toBeVisible()
  await expect(page.getByText('Needed for the result.')).toBeVisible()

  await tab(page, 'History').click()
  const newest = page.getByRole('list', { name: 'History' }).getByRole('listitem').first()
  await expect(newest).toContainText('Test Analyst changed Buyback price from ₹640 to ₹700')
  await expect(newest).toContainText('The price was raised')
})

test('each check has its result, reason and source', async ({ page, browser }, info) => {
  const { url } = await addFiling(page, browser, info)
  await page.goto(`${url}?view=checks`)
  const check = (title) => page.getByRole('listitem').filter({ hasText: title })
  const size = check('Buyback no larger than 25%')
  await expect(size).toContainText('Not checked. The size of the buyback is missing.')
  await expect(size.getByRole('link')).toHaveAttribute('href', /sebi\.gov\.in/)

  await tab(page, 'Terms').click()
  let form = await openCorrection(page, 'Share of capital and reserves')
  await form.getByLabel('Correct value').fill('9.72')
  await form.getByLabel('Reason').fill('Page 1')
  await form.getByRole('button', { name: 'Save' }).click()
  await expect(effect(page).getByRole('row', { name: /^Buyback no larger/ })).toContainText('Pass')

  form = await openCorrection(page, 'Offer closes')
  await form.getByLabel('Correct value').fill('2027-03-18')
  await form.getByLabel('Reason').fill('Testing')
  await form.getByRole('button', { name: 'Save' }).click()
  await expect(effect(page).getByRole('row', { name: /^Offer open for 5/ })).toContainText('Fail')
  await tab(page, 'Checks').click()
  await expect(check('Offer open for 5 working days')).toContainText('Fail. Open for 4 working days')
})

test('approving writes one report with the approved values', async ({ page, browser }, info) => {
  const { id, url, company } = await addFiling(page, browser, info)
  await page.goto(url)
  await signIn(page, 'approver')
  await page.reload()
  const approve = page.getByRole('region', { name: 'Decision' }).getByRole('button', { name: 'Approve' })
  await expect(approve).toBeDisabled()
  await expect(page.getByText('First correct: Share of capital and reserves.')).toBeVisible()
  await settle(page, id)
  await correct(page, id, 'offer_price', '700')
  await page.reload()

  await page.getByLabel('Notes').fill('Promoters stay out.\nCheck the bank details.')
  await expect(approve).toBeDisabled()
  await page.getByRole('button', { name: 'Save notes' }).click()
  await approve.click()
  const dialog = page.getByRole('dialog', { name: 'Approve this filing?' })
  await expect(dialog).toContainText('an investor with 100 shares and a market price of ₹500.00')
  await dialog.getByRole('button', { name: 'Approve' }).dblclick()

  const report = page.getByRole('article', { name: 'Report' })
  await expect(report).toBeVisible({ timeout: 60_000 })
  await expect(report).toContainText(
    `${company} wants to buy back up to 12,50,000 shares and pays ₹700 for each.`,
  )
  await expect(report).toContainText('Worded by AI.')
  await expect(report).toContainText('Promoters stay out.')
  await expect(report).toContainText('Tendering leaves you ₹2,400.00 more after tax')
  await expect(report).toContainText('Approved by Test Approver on')
  await expect(report.getByRole('row', { name: /^Buyback price/ })).toContainText('Test Approver: Read on page 1')

  await tab(page, 'History').click()
  const events = page.getByRole('list', { name: 'History' })
  await expect(events.getByText('approved the filing')).toHaveCount(1)
  await expect(events.getByText('wrote the report')).toHaveCount(1)
  await tab(page, 'Terms').click()
  await expect(page.getByRole('button', { name: /^Edit / })).toHaveCount(0)
  await expect(page.getByRole('region', { name: 'Decision' })).toHaveCount(0)
})

test('the report can be downloaded as PDF and JSON, and printed', async ({ page, browser }, info) => {
  const { id, url, company } = await addFiling(page, browser, info)
  await signIn(page, 'approver')
  await settle(page, id)
  await page.goto(url)
  await page.getByRole('button', { name: 'Approve' }).click()
  await page.getByRole('dialog').getByRole('button', { name: 'Approve' }).click()
  const report = page.getByRole('article', { name: 'Report' })
  await expect(report).toBeVisible({ timeout: 60_000 })

  const download = async (name) => {
    const waiting = page.waitForEvent('download')
    await report.getByRole('link', { name }).click()
    const file = await waiting
    return { name: file.suggestedFilename(), content: await readFile(await file.path()) }
  }
  const pdf = await download('Download PDF')
  expect(pdf.name).toBe(`${company} buyback report.pdf`)
  expect(pdf.content.subarray(0, 5).toString()).toBe('%PDF-')
  const json = await download('Download JSON')
  expect(json.name).toBe(`${company} buyback report.json`)
  // Both show the same as the page. The API's own tests read the PDF.
  const exported = JSON.parse(json.content)
  expect(exported.terms).toHaveLength(14)
  for (const { label, shown } of exported.terms) {
    await expect(report.getByRole('row').filter({ hasText: label }).first()).toContainText(shown)
  }
  await expect(report).toContainText(exported.summary)

  await page.emulateMedia({ media: 'print' })
  await expect(report).toBeVisible()
  await expect(page.getByRole('navigation')).toHaveCount(0)
  await expect(page.getByRole('region', { name: 'Pages of the filing' })).toHaveCount(0)
  await expect(report.getByRole('button', { name: 'Print' })).toHaveCount(0)
})

test('open terms come first and stay in place while they are settled', async ({ page, browser }, info) => {
  const { url } = await addFiling(page, browser, info)
  await page.goto(url)
  const first = page.getByRole('region', { name: 'Check these first' })
  await expect(first.locator('ul > li')).toHaveCount(2)
  await expect(first).toContainText('Price on the record date')
  const form = await openCorrection(page, 'Share of capital and reserves')
  await form.getByLabel('Correct value').fill('9.72')
  await form.getByLabel('Reason').fill('Page 1')
  await form.getByRole('button', { name: 'Save' }).click()
  await expect(effect(page)).toBeVisible()
  await expect(first).toContainText('Corrected')
  await tab(page, 'History').click()
  await tab(page, 'Terms').click()
  await expect(first.locator('ul > li')).toHaveCount(1)
})

test('a filing can be reviewed with the keyboard', async ({ page, browser, isMobile }, info) => {
  test.skip(isMobile, 'phones have no keyboard')
  const { url } = await addFiling(page, browser, info)
  await page.goto(url)
  await expect(page.getByRole('region', { name: 'Check these first' })).toBeVisible()
  const press = (key) => page.keyboard.press(key)
  const row = (name) => page.locator(`#term-${name}`)

  await press('n')
  await expect(row('size_percent')).toBeFocused()
  await press('n')
  await expect(row('record_price')).toBeFocused()
  await press('j')
  await expect(row('company_name')).toBeFocused()
  await press('j')
  await expect(row('offer_price')).toBeFocused()
  await expect(page.getByRole('img', { name: 'Marked: ₹ 640/-' })).toBeInViewport()
  await press('k')
  await expect(row('company_name')).toBeFocused()
  await press('j')
  await press('e')
  const form = page.getByRole('form', { name: 'Edit Buyback price' })
  await expect(form.getByLabel('Correct value')).toBeFocused()
  await expect(form.getByLabel('Correct value')).toHaveValue('640') // the "e" isn't in it
  await page.keyboard.type('jn') // in a field, letters are letters
  await expect(form.getByLabel('Correct value')).toHaveValue('640jn')
  await form.getByRole('button', { name: 'Cancel' }).click()
  await expect(row('offer_price')).toBeFocused()

  await press('?')
  const help = page.getByRole('dialog', { name: 'Keyboard shortcuts' })
  await help.getByLabel('Use these shortcuts').uncheck()
  await press('Escape')
  await expect(help).toHaveCount(0)
  await page.reload()
  await expect(page.getByRole('region', { name: 'Check these first' })).toBeVisible()
  await press('n')
  await press('?')
  await expect(help).toHaveCount(0)
  await expect(row('size_percent')).not.toBeFocused()
  await page.getByRole('button', { name: 'Keyboard shortcuts' }).click() // the way back
  await help.getByLabel('Use these shortcuts').check()
  await help.getByRole('button', { name: 'Close' }).click()
  await press('n')
  await expect(row('size_percent')).toBeFocused()
})

test('a number the AI made up never reaches the report', async ({ page, browser }, info) => {
  const { id, url } = await addFiling(page, browser, info, 'Invented')
  await signIn(page, 'approver')
  await settle(page, id)
  await page.goto(url)
  await page.getByRole('button', { name: 'Approve' }).click()
  await page.getByRole('dialog').getByRole('button', { name: 'Approve' }).click()
  const report = page.getByRole('article', { name: 'Report' })
  await expect(report).toContainText('Put together by code, not by AI.', { timeout: 60_000 })
  await expect(report).toContainText('its shares at ₹640 each. It buys up to 12,50,000 shares. The total amount is up to ₹80 crore.')
  await expect(report).not.toContainText('641')
})

test('rejecting needs a reason and ends the review', async ({ page, browser }, info) => {
  const { url } = await addFiling(page, browser, info)
  await signIn(page, 'approver')
  await page.goto(url)
  await page.getByRole('button', { name: 'Reject' }).click()
  const dialog = page.getByRole('dialog', { name: 'Reject this filing?' })
  await page.keyboard.press('Escape')
  await expect(dialog).toHaveCount(0)
  await page.getByRole('button', { name: 'Reject' }).click()
  await dialog.getByRole('button', { name: 'Reject' }).click()
  await expect(dialog).toBeVisible() // the reason is missing
  await dialog.getByLabel('Reason').fill('A duplicate of another filing')
  await dialog.getByRole('button', { name: 'Reject' }).click()
  await expect(page.getByRole('heading', { name: 'Rejected by Test Approver' })).toBeVisible()
  await expect(page.getByText('A duplicate of another filing')).toBeVisible()
  await expect(page.getByRole('button', { name: /^Edit |Approve|Reject/ })).toHaveCount(0)
})

test('someone else\'s change is shown before anything is overwritten', async ({ page, browser }, info) => {
  const { id, url } = await addFiling(page, browser, info)
  await page.goto(url)
  const form = await openCorrection(page, 'Buyback price')
  await form.getByLabel('Correct value').fill('650')
  await form.getByLabel('Reason').fill('Mine')
  await correct(page, id, 'offer_price', '660') // meanwhile, somewhere else
  await form.getByRole('button', { name: 'Save' }).click()
  await expect(form.getByRole('alert')).toContainText('Someone else changed this filing')
  await expect(term(page, 'Buyback price')).toContainText('₹660')
  await form.getByRole('button', { name: 'Save' }).click() // now it is a decision
  await expect(form).toHaveCount(0)
  await expect(term(page, 'Buyback price')).toContainText('₹650')
})

test('roles see only what they may do', async ({ page, browser }, info) => {
  const { url } = await addFiling(page, browser, info)
  await page.goto(url)
  await expect(page.getByRole('button', { name: 'Edit Buyback price' })).toBeVisible()
  await expect(page.getByLabel('Notes')).toBeVisible()
  await expect(page.getByText('Someone with the Approver role decides.')).toBeVisible()
  await expect(page.getByRole('button', { name: /Approve|Reject/ })).toHaveCount(0)

  await signIn(page, 'viewer')
  await page.reload()
  await expect(page.getByRole('banner')).toContainText('Test Viewer')
  await expect(term(page, 'Buyback price')).toContainText('₹640')
  await expect(page.getByRole('button', { name: /^Edit |Approve|Reject|Save/ })).toHaveCount(0)
  await expect(page.getByLabel('Notes')).toHaveCount(0)
  await tab(page, 'Outcome').click()
  await expect(page.getByText("Price on the record date: The filing doesn't give this.")).toBeVisible()
  await page.goto('/filings')
  await expect(page.getByRole('table')).toBeVisible()
  await expect(page.getByText('Upload a filing')).toHaveCount(0)
})

test('the review fits a small screen', async ({ page, browser }, info) => {
  await page.setViewportSize({ width: 320, height: 640 })
  const { id, url } = await addFiling(page, browser, info)
  await signIn(page, 'approver')
  await settle(page, id)
  const fits = async () =>
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
      ),
    ).toBe(0)
  await page.goto(url)
  const form = await openCorrection(page, 'Small shareholders')
  await fits()
  await form.getByLabel('Shares bought').fill('5')
  await form.getByLabel('Reason').fill('Testing')
  await form.getByRole('button', { name: 'Save' }).click()
  await expect(effect(page)).toContainText('Shares accepted')
  await expect(term(page, 'Small shareholders')).toContainText('5 for every 33')
  await fits()
  for (const view of ['Outcome', 'Checks', 'Agents', 'History']) {
    await tab(page, view).click()
    await expect(tab(page, view)).toHaveAttribute('aria-current', 'page')
    await fits()
  }
  await page.getByRole('button', { name: 'Approve' }).click()
  await page.getByRole('dialog').getByRole('button', { name: 'Approve' }).click()
  await expect(page.getByRole('article', { name: 'Report' })).toBeVisible({ timeout: 60_000 })
  await fits()
})
