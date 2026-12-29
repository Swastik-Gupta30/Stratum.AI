import { useState } from 'react'
import { useForget, useLessons, useMay } from '../api'
import { Dialog } from '../components/Dialog'
import { LoadError } from '../components/LoadError'
import { Loading } from '../components/Loading'
import { button } from '../components/looks'
import { when } from './filing/value'

export function Lessons() {
  const { data, error, refetch } = useLessons()
  return (
    <>
      <title>Lessons · CAACE</title>
      <h1 className="text-3xl font-bold tracking-tight">Lessons</h1>
      <p className="mt-2 mb-6 max-w-2xl text-muted">
        When an approved filing had a correction, CAACE remembers what went wrong and where to look.
        The agents read the lessons that fit before they search the next filing. Numbers, months and
        company names are replaced by # and …, so an old value can’t end up in a new filing.
      </p>
      {error ? (
        <LoadError error={error} onRetry={() => refetch()} />
      ) : data ? (
        <List lessons={data} />
      ) : (
        <Loading>Loading lessons…</Loading>
      )}
    </>
  )
}

function List({ lessons }) {
  const mayRemove = useMay('APPROVER')
  const [removing, setRemoving] = useState(null)
  if (lessons.length === 0) {
    return (
      <div className="rounded-lg border border-line bg-panel px-6 py-14 text-center">
        <p className="text-lg font-semibold">No lessons yet</p>
        <p className="mx-auto mt-1 max-w-md text-muted">
          Correct a term and approve the filing. The correction shows up here.
        </p>
      </div>
    )
  }
  return (
    <>
      <ul aria-label="Lessons" className="divide-y divide-line rounded-lg border border-line">
        {lessons.map((lesson) => (
          <li key={lesson.id} className="flex flex-wrap items-start gap-x-6 gap-y-3 p-4">
            <div className="min-w-0 flex-1 basis-64 wrap-anywhere">
              <h2 className="font-semibold">{lesson.label}</h2>
              <p className="mt-1">{lesson.problem}</p>
              <p className="mt-1">The correction’s reason: “{lesson.reason}”</p>
              {lesson.wording && (
                <p className="mt-1 text-muted">How the filing put it: “{lesson.wording}”</p>
              )}
              <p className="mt-2 text-sm text-muted">
                From {lesson.company_name ?? 'a filing without a name'},{' '}
                <time dateTime={lesson.created_at}>{when(lesson.created_at)}</time>
              </p>
            </div>
            {mayRemove && (
              <button
                type="button"
                aria-label={`Remove the lesson about ${lesson.label}`}
                onClick={() => setRemoving(lesson)}
                className={button.plain}
              >
                Remove
              </button>
            )}
          </li>
        ))}
      </ul>
      {removing && <Remove lesson={removing} onClose={() => setRemoving(null)} />}
    </>
  )
}

function Remove({ lesson, onClose }) {
  const forget = useForget()
  return (
    <Dialog title="Remove this lesson?" onClose={onClose}>
      <p className="mt-2">
        The agents won’t use it any more. The filing and its correction stay as they are.
      </p>
      <p role="alert" className="mt-2 text-bad">
        {forget.error?.message}
      </p>
      <div className="mt-5 flex flex-wrap gap-3">
        <button
          type="button"
          disabled={forget.isPending}
          onClick={() => forget.mutate(lesson.id, { onSuccess: onClose })}
          className={button.danger}
        >
          Remove
        </button>
        <button type="button" onClick={onClose} className={button.plain}>
          Cancel
        </button>
      </div>
    </Dialog>
  )
}
