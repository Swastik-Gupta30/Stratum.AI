import { Outlet } from 'react-router'
import { useSession, useSignIn } from '../api'
import { button, input } from './looks'
import { LoadError } from './LoadError'

/** Shows the page to people who are signed in, and the sign-in form to everyone else. */
export function SignedIn() {
  const { data: session, error, refetch } = useSession()
  if (session?.user) return <Outlet />
  if (error) return <LoadError error={error} onRetry={() => refetch()} />
  if (!session) return <p role="status" className="text-muted">Loading…</p>
  return (
    <div className="mx-auto max-w-sm">
      <title>Sign in · CAACE</title>
      <h1 className="mb-6 text-3xl font-bold tracking-tight">Sign in</h1>
      {session.accounts_exist ? <Form /> : <FirstAccount />}
      <p className="mt-6 text-sm text-muted">The calculator works without an account.</p>
    </div>
  )
}

function Form() {
  const signIn = useSignIn()
  return (
    <form
      onSubmit={(event) => {
        event.preventDefault()
        signIn.mutate(Object.fromEntries(new FormData(event.currentTarget)))
      }}
      className="space-y-4"
    >
      {[
        ['username', 'Username', 'text', 'username'],
        ['password', 'Password', 'password', 'current-password'],
      ].map(([name, label, type, autoComplete]) => (
        <div key={name}>
          <label htmlFor={name} className="mb-1 block text-sm font-semibold">
            {label}
          </label>
          <input
            id={name}
            name={name}
            type={type}
            autoComplete={autoComplete}
            autoCapitalize="none"
            required
            className={input}
          />
        </div>
      ))}
      {signIn.error && (
        <p role="alert" className="text-bad">
          {signIn.error.message}
        </p>
      )}
      <button type="submit" disabled={signIn.isPending} className={button.main}>
        {signIn.isPending ? 'Signing in…' : 'Sign in'}
      </button>
    </form>
  )
}

function FirstAccount() {
  return (
    <>
      <p>There is no account yet. Create the first one in a terminal, in CAACE's folder:</p>
      <pre className="my-4 rounded-md bg-panel p-4 text-sm whitespace-pre-wrap wrap-anywhere">
        docker compose exec api python -m caace.users add yourname "Your Name" approver
      </pre>
      <p>It asks you for a password. Then reload this page.</p>
    </>
  )
}
