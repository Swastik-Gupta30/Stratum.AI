import { expect } from '@playwright/test'
import { signIn } from './accounts.js'
import { filingPdf, kinds } from './letter.js'

/**
 * The start of a name that no other test has, such as "laptopbhjig". It has no digits, because
 * some tests make sure that a certain number is nowhere on the page.
 */
export const unique = ({ name }) =>
  name + [...`${Date.now()}${Math.floor(Math.random() * 1000)}`].map((digit) => 'abcdefghij'[digit]).join('')

/** A filing that was read and waits for review. The server keeps them, so each has its own company. */
export async function addFiling(page, browser, { project }, note = '', kind = 'letter', change) {
  // "Banyan Looms Limited" becomes "laptopbcd Looms Limited": the fake AI knows the last words.
  const company = kinds[kind].replace('Banyan', `${unique(project)}${note}`)
  await signIn(page, 'analyst')
  const reply = await page.request.post('/api/filings', {
    multipart: {
      file: {
        name: `${kind}.pdf`,
        mimeType: 'application/pdf',
        buffer: await filingPdf(browser, kind, company, change),
      },
    },
  })
  const { id } = await reply.json()
  const status = async () => (await (await page.request.get(`/api/filings/${id}`)).json()).status
  await expect.poll(status, { timeout: 90_000 }).toBe('IN_REVIEW')
  return { id, company, url: `/filings/${id}` }
}

/** Corrects a term without the page. */
export async function correct(page, id, name, value, reason = 'Read on page 1') {
  const { version } = await (await page.request.get(`/api/filings/${id}`)).json()
  const reply = await page.request.put(`/api/filings/${id}/terms/${name}`, {
    data: { version, value, reason },
  })
  expect(reply.ok()).toBe(true)
}

/** Settles the two terms the fake AI leaves open. */
export async function settle(page, id) {
  await correct(page, id, 'size_percent', '9.72')
  await correct(page, id, 'record_price', '500')
}

export const term = (page, label) =>
  page.getByRole('listitem').filter({ has: page.getByText(label, { exact: true }) })
/** On a phone, choosing a term shows the PDF instead of the details. */
export async function backToDetails(page) {
  const details = page.getByRole('button', { name: 'Details', exact: true })
  if (await details.isVisible()) await details.click()
}
export const tab = (page, name) =>
  page.getByRole('navigation', { name: 'Parts of this filing' }).getByRole('link', { name })
