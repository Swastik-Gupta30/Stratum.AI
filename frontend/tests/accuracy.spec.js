// The Accuracy page shows what the API works out from the saved AI replies, and nothing else.
import { expect, test } from '@playwright/test'

const titles = { held_back: 'New to CAACE', tuned: 'Used while building' }

test('the accuracy page matches the latest measurement', async ({ page }) => {
  const accuracy = await (await page.request.get('/api/accuracy')).json()
  await page.goto('/')
  const menu = page.getByRole('button', { name: 'Menu' })
  if (await menu.isVisible()) await menu.click()
  await page.getByRole('link', { name: 'Accuracy' }).first().click()
  await expect(page).toHaveURL(/\/accuracy$/)

  for (const [key, title] of Object.entries(titles)) {
    // Without a result for new filings, the last one is shown, under its own title.
    const last = key === 'held_back' && accuracy[key].filings === 0
    const { filings, terms, counts } = last ? accuracy.last_fair_test : accuracy[key]
    const name = `${last ? 'The last fair test' : title}, together`
    const together = page.getByRole('region', { name })
    await expect(together).toContainText(`${counts.right} of ${terms} terms in ${filings} filing`)
    await expect(together).toContainText(`${counts.wrong || 'None'} wrong but Verified`)
    for (const company of accuracy[key].not_read) {
      await expect(page.getByRole('region', { name: title, exact: true })).toContainText(company)
    }
  }

  const search = page.getByRole('region', { name: 'Does the search find the right place?' })
  const { ways, terms: values, not_found: notFound } = accuracy.search
  for (const { found } of ways) await expect(search).toContainText(`${found} of ${values}`)
  const forQuestions = search.getByRole('table').first().getByRole('row')
  await expect(forQuestions).toHaveCount(accuracy.search.questions.length + 1)
  for (const [index, { step, top_five: topFive }] of accuracy.search.questions.entries()) {
    await expect(forQuestions.nth(index + 1)).toContainText(step)
    const share = Math.floor((topFive / values) * 1000) / 10
    await expect(forQuestions.nth(index + 1)).toContainText(`${share}%`)
  }
  await search.getByText('What CAACE’s search doesn’t bring up').click()
  for (const { company, labels } of notFound) {
    await expect(search.getByText(`${company}: ${labels.join(', ')}`)).toBeVisible()
  }

  const ask = page.getByRole('region', { name: 'Does Ask answer correctly?' })
  await expect(ask).toHaveCount(accuracy.ask ? 1 : 0)
  if (accuracy.ask) {
    const { counts, questions } = accuracy.ask
    await expect(ask.getByRole('row', { name: /^Right / })).toContainText(
      `${counts.right} of ${questions.length}`,
    )
    await expect(ask.getByRole('row', { name: /^Not the expected answer / })).toContainText(
      `${counts.wrong} of ${questions.length}`,
    )
    await ask.getByText('Every question').click()
    await expect(ask.getByRole('listitem')).toHaveCount(questions.length)
  }

  for (const result of accuracy.results) {
    const filing = page
      .getByRole('region', { name: titles[result.held_back ? 'held_back' : 'tuned'], exact: true })
      .getByRole('listitem')
      .filter({ has: page.getByRole('link', { name: result.company }) })
    const all = Object.values(result.counts).reduce((sum, count) => sum + count)
    await expect(filing).toContainText(`${result.counts.right} of ${all} right`)
    for (const miss of result.misses) await expect(filing).toContainText(miss.label)
  }
})

test('a mistake is shown as one', async ({ page }) => {
  const none = { filings: 0, terms: 0, counts: {}, unsure_but_right: 0, not_read: [] }
  const miss = { label: 'Offer price', kind: 'money', verdict: 'wrong', is_right: false }
  const counts = { right: 18, unsure: 0, missed: 0, wrong: 1 }
  await page.route('**/api/accuracy', (route) =>
    route.fulfill({
      json: {
        model: 'a/model',
        critic: 'a/critic',
        held_back: { filings: 1, terms: 19, counts, unsure_but_right: 0, not_read: [] },
        tuned: none,
        agents: {
          filings: 1,
          terms: 19,
          without_agents: { right: 15, unsure: 2, missed: 0, wrong: 2 },
          with_agents: counts,
        },
        search: {
          measured_on: '2026-12-30',
          filings: 1,
          terms: 19,
          ways: [{ way: 'All three', found: 19 }],
          questions: [{ step: 'Keywords and meaning', first: 10, top_five: 15 }],
          not_found: [],
        },
        ask: {
          measured_on: '2026-12-30',
          counts: { right: 1, unsure: 0, missed: 1, wrong: 1 },
          questions: [
            {
              company: 'Banyan Looms Limited',
              question: 'Who is the registrar?',
              answer: 'Example Registrars',
              verdict: 'wrong',
              shown: ['The manager is Example Capital.'],
            },
            {
              company: 'Banyan Looms Limited',
              question: 'What does the CEO earn?',
              answer: null,
              verdict: 'right',
              shown: [],
            },
            {
              company: 'Banyan Looms Limited',
              question: 'Can I change my mind?',
              answer: 'No.',
              verdict: 'missed',
              shown: [],
              error: 'The AI failed.',
            },
          ],
        },
        results: [
          {
            company: 'Banyan Looms Limited',
            event_type: 'OPEN_OFFER',
            url: 'https://example.com',
            held_back: true,
            read_on: '2026-12-30',
            seconds: 60,
            calls: 4,
            tokens: 8000,
            pages: 50,
            failure: null,
            cut_short: true,
            counts,
            misses: [{ ...miss, value: '80', written: '₹ 80', answer: '90', note: null }],
          },
        ],
      },
    }),
  )
  await page.goto('/accuracy')
  // 18 of 19 is 94.7%: never rounded up to the target.
  await expect(page.getByText('94.7% right')).toBeVisible()
  await expect(page.getByText('1 wrong but Verified')).toBeVisible()
  await expect(page.getByText('CAACE: ₹80. In the filing: ₹90.')).toBeVisible()
  await expect(page.getByText('second look is missing')).toBeVisible()
  await expect(page.getByText('Nothing measured yet.')).toBeVisible()
  const ask = page.getByRole('region', { name: 'Does Ask answer correctly?' })
  await expect(ask.getByRole('row', { name: 'Not the expected answer 1 of 3', exact: true })).toBeVisible()
  await ask.getByText('Every question').click()
  await expect(ask.getByText('CAACE: The manager is Example Capital.')).toBeVisible()
  await expect(ask.getByText('Right answer: The filing doesn’t say.')).toBeVisible()
  await expect(ask.getByText('CAACE: The AI failed.')).toBeVisible()
  const agents = page.getByRole('region', { name: 'What the agents add' })
  await expect(agents.getByRole('row', { name: 'Right 15 18', exact: true })).toBeVisible()
  await expect(agents.getByRole('row', { name: 'Wrong but Verified 2 1', exact: true })).toBeVisible()
})
