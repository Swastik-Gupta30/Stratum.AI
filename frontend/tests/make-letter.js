// Writes letter.html as a PDF, for the tests and as the sample of the site: node tests/make-letter.js
import { writeFile } from 'node:fs/promises'
import { chromium } from '@playwright/test'
import { letterPdf } from './letter.js'

const browser = await chromium.launch()
const pdf = await letterPdf(browser)
for (const file of ['../../backend/tests/files/letter.pdf', '../public/sample-letter.pdf']) {
  await writeFile(new URL(file, import.meta.url), pdf)
}
await browser.close()
