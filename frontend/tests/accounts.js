// The accounts are made by backend/tests/add_test_accounts.py.
export const password = 'only-for-browser-tests'

/** Signs in without the form. The page and `page.request` share the cookie. */
export async function signIn(page, username) {
  const reply = await page.request.post('/api/session', { data: { username, password } })
  if (!reply.ok()) throw new Error(`Couldn't sign in: ${await reply.text()}`)
}
