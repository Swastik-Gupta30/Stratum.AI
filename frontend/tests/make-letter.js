// Writes the made-up filings as PDFs, for the tests and as the samples of the site:
//   node tests/make-letter.js
import { copyFile, writeFile } from 'node:fs/promises'
import { chromium } from '@playwright/test'
import { filingPdf, kinds } from './letter.js'

const browser = await chromium.launch()
for (const kind of Object.keys(kinds)) {
  const file = new URL(`../../backend/tests/files/${kind}.pdf`, import.meta.url)
  await writeFile(file, await filingPdf(browser, kind))
  const sample = kind === 'letter' ? 'sample-letter' : `sample-${kind}`
  await copyFile(file, new URL(`../public/${sample}.pdf`, import.meta.url))
}
await browser.close()
