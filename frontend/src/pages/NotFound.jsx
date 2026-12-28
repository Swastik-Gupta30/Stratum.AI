import { Link } from 'react-router'

export function NotFound() {
  return (
    <>
      <title>Page not found · CAACE</title>
      <h1 className="text-3xl font-bold tracking-tight">Page not found</h1>
      <Link to="/filings" className="mt-4 inline-block underline underline-offset-4">
        Go to filings
      </Link>
    </>
  )
}
