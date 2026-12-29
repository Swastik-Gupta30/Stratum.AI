import { Link, NavLink, Outlet } from 'react-router'
import { useSession, useSignOut, useStatus } from './api'
import { StatusMark } from './components/StatusMark'
import { serviceNames } from './serviceNames'

const navLink = ({ isActive }) =>
  `flex min-h-11 items-center rounded-md px-2 md:px-3 ${isActive ? 'bg-white/15 font-semibold' : 'hover:bg-white/10'}`

export function Shell() {
  const status = useStatus()
  // Checked first: after an outage starts, the last good answer is still in `data`.
  const problems = status.error
    ? [{ id: 'server', text: status.error.message }]
    : (status.data?.services ?? [])
        .filter((service) => !service.ok)
        .map((service) => ({
          id: service.id,
          text: `${serviceNames[service.id]}: ${service.message}`,
        }))

  return (
    <div className="flex min-h-dvh flex-col md:flex-row print:block">
      <a href="#main" className="sr-only focus:not-sr-only">
        Skip to content
      </a>
      <header className="flex flex-wrap items-center justify-between gap-x-4 bg-navy px-4 py-2 text-white print:hidden md:sticky md:top-0 md:h-dvh md:w-60 md:flex-col md:flex-nowrap md:items-stretch md:px-3 md:py-5">
        <Link to="/" className="flex min-h-11 items-center gap-2.5 text-lg font-bold md:mb-4 md:px-3">
          <img src="/icon.svg" alt="" className="size-7 rounded-md ring-1 ring-white/25" />
          CAACE
        </Link>
        <nav
          aria-label="Main"
          className="-mx-2 flex flex-wrap gap-x-1 max-md:order-last max-md:basis-full md:mx-0 md:flex-1 md:flex-col md:flex-nowrap md:gap-1"
        >
          <NavLink to="/filings" className={navLink}>
            Filings
          </NavLink>
          <NavLink to="/lessons" className={navLink}>
            Lessons
          </NavLink>
          <NavLink to="/calculator" className={navLink}>
            Calculator
          </NavLink>
          <NavLink to="/accuracy" className={navLink}>
            Accuracy
          </NavLink>
          <NavLink to="/status" className={navLink}>
            Status
          </NavLink>
        </nav>
        <Account />
      </header>

      <div className="min-w-0 flex-1">
        <div role="alert" className="print:hidden">
          {problems.length > 0 && (
            <div className="flex flex-wrap items-start justify-between gap-x-6 gap-y-2 border-b border-bad/30 bg-bad-soft px-4 py-3 md:px-10">
              <ul className="space-y-1">
                {problems.map((problem) => (
                  <li key={problem.id} className="flex gap-2.5">
                    <StatusMark ok={false} />
                    <span className="min-w-0 wrap-anywhere">{problem.text}</span>
                  </li>
                ))}
              </ul>
              <Link to="/status" className="font-semibold underline underline-offset-4">
                See details
              </Link>
            </div>
          )}
        </div>
        <main id="main" className="mx-auto max-w-5xl px-4 py-8 has-data-wide:max-w-[100rem] md:px-10 md:py-12 print:max-w-none print:p-0">
          <Outlet />
        </main>
      </div>
    </div>
  )
}

const roleNames = { VIEWER: 'Viewer', ANALYST: 'Analyst', APPROVER: 'Approver' }

function Account() {
  const user = useSession().data?.user
  const signOut = useSignOut()
  if (!user) return null
  return (
    <div className="flex min-w-0 flex-wrap items-center justify-between gap-x-3 md:border-t md:border-white/15 md:px-3 md:pt-3">
      <p className="min-w-0 text-sm wrap-anywhere">
        <span className="font-semibold">{user.name}</span>
        <span className="text-white/75 max-md:hidden md:block"> {roleNames[user.role]}</span>
      </p>
      <button
        type="button"
        disabled={signOut.isPending}
        onClick={() => signOut.mutate()}
        className="min-h-11 cursor-pointer text-sm underline underline-offset-4"
      >
        Sign out
      </button>
    </div>
  )
}
