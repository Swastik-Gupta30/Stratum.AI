// Writes backend/tests/files/letter.pdf from letter.html: node tests/make-letter.js
import { writeFile } from 'node:fs/promises'
import { chromium } from '@playwright/test'
import { letterPdf } from './letter.js'

const browser = await chromium.launch()
const file = new URL('../../backend/tests/files/letter.pdf', import.meta.url)
await writeFile(file, await letterPdf(browser))
await browser.close()
