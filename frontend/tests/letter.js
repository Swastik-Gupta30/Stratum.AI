import { readFile } from 'node:fs/promises'

/** The made-up filings in backend/tests/files, and the company that each is about. */
export const kinds = {
  letter: 'Banyan Looms Limited',
  'open-offer': 'Banyan Mills Limited',
  'rights-issue': 'Banyan Foods Limited',
  merger: 'Banyan Cables Limited',
  demerger: 'Banyan Paper Limited',
}

/** A made-up filing as a PDF. Every company name gives a different file, and `change` can edit it. */
export async function filingPdf(browser, kind, company = kinds[kind], change = (html) => html) {
  const file = new URL(`../../backend/tests/files/${kind}.html`, import.meta.url)
  const html = await readFile(file, 'utf8')
  return printPdf(browser, change(html.replaceAll(kinds[kind], company)))
}

export const letterPdf = (browser, company) => filingPdf(browser, 'letter', company)

export async function printPdf(browser, content) {
  const page = await browser.newPage()
  await page.setContent(content)
  const margin = { top: '15mm', bottom: '15mm', left: '15mm', right: '15mm' }
  const pdf = await page.pdf({ format: 'A4', margin })
  await page.close()
  return pdf
}
