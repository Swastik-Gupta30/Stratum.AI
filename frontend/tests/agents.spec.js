// These use the real API, worker and database, with a fake AI. See docker-compose.browser-test.yml.
import { expect, test } from '@playwright/test'
import { signIn } from './accounts.js'
import { addFiling, backToDetails, correct, settle, tab, term } from './filing.js'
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
  for (const name of ['PDF reader', 'Dates agent', 'Critic', 'Supervisor', 'Auditor']) {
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
  await expect(page.getByRole('main').getByText('Searching again', { exact: true })).toBeVisible()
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

test('a question is answered with a place in the PDF', async ({ page, browser }, info) => {
  const { url } = await addFiling(page, browser, info)
  await page.goto(url)
  await tab(page, 'Ask').click()
  await page.getByRole('button', { name: 'Will the promoters take part?' }).click()
  await page.getByRole('button', { name: 'Ask', exact: true }).click()

  const questions = page.getByRole('list', { name: 'Questions' }).locator('> li')
  await expect(questions).toHaveCount(1)
  const answer = questions.first()
  await expect(answer).toContainText('Test Analyst')
  const statement = answer.getByRole('button', { name: /^No, the promoters said on February 25/ })
  await expect(statement).toContainText('Page 3', { timeout: 60_000 })
  await expect(statement).toContainText('“have expressed their intention to not participate')
  await answer.getByText('How the agent got there').click()
  await expect(answer).toContainText('“Intention to participate in the Buyback”.')
  await expect(answer).toContainText('Searched for the question. Best passages, sorted by Cohere:')
  await expect(answer).toContainText('Searched for “intention to participate”.')
  await expect(answer).toContainText('The critic agreed with 1 of 1.')

  await statement.click()
  await expect(page.getByRole('img', { name: 'Page 3 of letter.pdf' })).toBeInViewport()
  await expect(page.getByRole('img', { name: /^Marked: .*intention to not participate/ })).toBeInViewport()
  await backToDetails(page)
  await expect(statement).toHaveAttribute('aria-pressed', 'true')

  // Newest first. What can't be proven is never shown, and what the critic doubts is marked.
  const ask = async (question) => {
    await page.getByLabel('Ask about this filing').fill(question)
    await page.getByRole('button', { name: 'Ask', exact: true }).click()
    await expect(questions.first()).toContainText(question)
    await expect(questions.first().getByRole('status')).toHaveCount(0, { timeout: 60_000 })
    return questions.first()
  }
  const invented = await ask('Please invent something')
  await expect(invented).toContainText('1 statement was left out')
  await expect(invented).not.toContainText('61%')
  await expect(await ask('Is there any doubt?')).toContainText(
    'The critic doubts this: The quote says the opposite.',
  )
  await expect(await ask('What is the weather?')).toContainText(
    'The agent found nothing in this filing that answers this.',
  )
  // Cohere can fail, and the question is answered all the same.
  const plain = await ask('What do the promoters do without Cohere?')
  await expect(plain).toContainText('No, the promoters said on February 25')
  await plain.getByText('How the agent got there').click()
  await expect(plain).toContainText("Cohere didn't sort them: The Cohere usage limit is reached.")
  await page.reload()
  await expect(questions).toHaveCount(5)

  await signIn(page, 'viewer')
  await page.reload()
  await expect(questions).toHaveCount(5)
  await expect(page.getByLabel('Ask about this filing')).toHaveCount(0)
})

test("a rule is explained with SEBI's own words", async ({ page, browser }, info) => {
  const { url } = await addFiling(page, browser, info)
  await signIn(page, 'viewer')
  await page.goto(`${url}?view=checks`)
  const name = 'Offer open for 5 working days'
  await page.getByRole('button', { name: `: ${name}` }).click()
  const explanation = page.getByRole('region', { name: `Explanation: ${name}` })
  await expect(explanation).toContainText('The offer must stay open for 5 working days.')
  await expect(explanation).toContainText('“shall remain open for a period of five working days.”')
  await expect(explanation).toContainText('(vi) The offer for buy-back shall remain open for a period')
  await expect(explanation.getByRole('link', { name: /^Regulation 9\(vi\)/ }).first()).toHaveAttribute(
    'href',
    /^https:\/\/www\.sebi\.gov\.in\/.*\.pdf#page=16$/,
  )
  await page.getByRole('button', { name: `: ${name}` }).click()
  await expect(explanation).toHaveCount(0)
})

/** The letter of a buyback that is open for longer than the rule says, and gives a reason. */
const longer = (html) =>
  html
    .replace('<td>March 19, 2027</td><td>Friday</td>', '<td>March 24, 2027</td><td>Wednesday</td>')
    .replace(
      '</table>',
      '</table><p>The Buyback Window stays open until March 24, 2027 because the depositories upgrade their systems.</p>',
    )

test('the auditor explains a failed check, and the result stays', async ({ page, browser }, info) => {
  const { url } = await addFiling(page, browser, info, '-Long', 'letter', longer)
  await signIn(page, 'viewer')
  await page.goto(`${url}?view=checks`)
  const name = 'Offer open for 5 working days'
  const check = page.getByRole('listitem').filter({ has: page.getByText(name, { exact: true }) })
  await expect(check.first()).toContainText(/Fail\. Open for \d working days\. It must be exactly 5\./)
  const found = page.getByRole('region', { name: `Auditor: ${name}` })
  const statement = found.getByRole('button', { name: /^The window stays open until March 24/ })
  await expect(statement).toContainText('“The Buyback Window stays open until March 24, 2027')
  await expect(found).toContainText("From SEBI's text")
  await expect(found.getByRole('link', { name: /^Regulation 9\(vi\)/ })).toHaveAttribute(
    'href',
    /^https:\/\/www\.sebi\.gov\.in\/.*\.pdf#page=16$/,
  )
  await found.getByText('How the auditor got there').click()
  await expect(found).toContainText('Asked the filing: “How long is the buyback open, and why?”')
  await expect(found).toContainText('The critic agreed with 2 of 2.')
  await expect(page.getByRole('button', { name: /^Ask the auditor/ })).toHaveCount(0)

  await statement.click()
  await expect(page.getByRole('img', { name: /^Marked: The Buyback Window stays/ })).toBeInViewport()
  await backToDetails(page)
  await expect(statement).toHaveAttribute('aria-pressed', 'true')

  await tab(page, 'Agents').click()
  await expect(agent(page, 'Auditor')).toContainText('Done')
  await expect(page.getByRole('region', { name: 'First reading' })).toContainText(
    `${name}: found 1 statement in the filing about this.`,
  )
})

test('a person sends the auditor after a correction', async ({ page, browser }, info) => {
  const { id, url } = await addFiling(page, browser, info)
  await page.goto(`${url}?view=checks`)
  await expect(page.getByText(/It must be exactly 5/)).toBeVisible()
  const send = page.getByRole('button', { name: /^Ask the auditor ?: Offer open for 5/ })
  await expect(send).toHaveCount(0) // it passes

  await correct(page, id, 'close_date', '2027-03-24')
  await page.reload()
  await send.click()
  const found = page.getByRole('region', { name: 'Auditor: Offer open for 5 working days' })
  await expect(found).toContainText('It found nothing in the filing that explains this.', {
    timeout: 60_000,
  })
  await expect(found).toContainText('The rule asks for a period of 5 working days.')
  await expect(found).toContainText('1 statement was left out, because no quote proves it.')
  await expect(found).not.toContainText('depositories')

  await correct(page, id, 'close_date', '2027-03-25') // what it found was about another date
  await page.reload()
  await expect(send).toBeVisible()
  await expect(found).toHaveCount(0)
  await signIn(page, 'viewer')
  await page.reload()
  await expect(page.getByText(/It must be exactly 5/)).toBeVisible()
  await expect(send).toHaveCount(0)
})
