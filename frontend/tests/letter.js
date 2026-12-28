import { readFile } from 'node:fs/promises'

const html = readFile(new URL('../../backend/tests/files/letter.html', import.meta.url), 'utf8')

/** The made-up letter of offer as a PDF. Every company name gives a different file. */
export async function letterPdf(browser, company = 'Banyan Looms Limited') {
  return printPdf(browser, (await html).replaceAll('Banyan Looms Limited', company))
}

export async function printPdf(browser, content) {
  const page = await browser.newPage()
  await page.setContent(content)
  const margin = { top: '15mm', bottom: '15mm', left: '15mm', right: '15mm' }
  const pdf = await page.pdf({ format: 'A4', margin })
  await page.close()
  return pdf
}
