import { useState } from 'react'
import { useChange, useMay } from '../../api'
import { button, input } from '../../components/looks'
import { Spinner, StatusMark } from '../../components/StatusMark'
import { when } from './value'

const examples = [
  'Will the promoters take part?',
  'What happens to fractions of a share?',
  'How do I tender my shares?',
]

/** Questions about the filing. Each statement of an answer opens the place it comes from. */
export function Ask({ filing, selected, onSelect }) {
  const mayAsk = useMay('ANALYST')
  const { questions } = filing
  return (
    <>
      {mayAsk && <Form filing={filing} />}
      {questions.length === 0 && !mayAsk && <p>Nobody has asked anything about this filing yet.</p>}
      <ol aria-label="Questions" className="space-y-8">
        {questions.map((question) => (
          <li key={question.id}>
            <h2 className="text-lg font-bold wrap-anywhere">{question.question}</h2>
            <p className="mb-3 text-sm text-muted">
              {question.by}, <time dateTime={question.asked_at}>{when(question.asked_at)}</time>
            </p>
            <Answer question={question} selected={selected} onSelect={onSelect} />
          </li>
        ))}
      </ol>
    </>
  )
}

function Form({ filing }) {
  const change = useChange(filing.id)
  const [question, setQuestion] = useState('')
  const isWaiting = filing.questions.some(isOpen)

  function send(event) {
    event.preventDefault()
    change.mutate(
      { method: 'POST', path: '/questions', body: { question } },
      { onSuccess: () => setQuestion('') },
    )
  }

  return (
    <form onSubmit={send} className="mb-8">
      <label htmlFor="question" className="mb-1 block font-semibold">
        Ask about this filing
      </label>
      <div className="flex flex-wrap gap-2">
        <input
          id="question"
          value={question}
          onChange={(event) => setQuestion(event.target.value)}
          required
          maxLength={300}
          autoComplete="off"
          aria-describedby="question-note"
          className={`${input} flex-1 basis-60`}
        />
        <button type="submit" disabled={change.isPending || isWaiting} className={button.main}>
          Ask
        </button>
      </div>
      <p id="question-note" className="mt-2 text-sm text-muted">
        Answers come only from this PDF, not from people's corrections. For your own shares, see
        Outcome.
      </p>
      {change.error && (
        <p role="alert" className="mt-2 text-bad">
          {change.error.message}
        </p>
      )}
      {filing.questions.length === 0 && (
        <ul aria-label="Examples" className="mt-3 flex flex-wrap gap-2">
          {examples.map((example) => (
            <li key={example}>
              <button
                type="button"
                onClick={() => setQuestion(example)}
                className="min-h-11 cursor-pointer rounded-md border border-line px-3 py-2 text-left text-sm hover:bg-panel"
              >
                {example}
              </button>
            </li>
          ))}
        </ul>
      )}
    </form>
  )
}

export const isOpen = ({ points, error }) => points === null && error === null

function Answer({ question, selected, onSelect }) {
  const { points, left_out: leftOut, error, steps } = question
  if (isOpen(question)) {
    return (
      <div role="status" className="rounded-lg border border-line bg-panel px-4 py-3">
        <p className="flex items-center gap-2 font-semibold">
          <Spinner />
          {steps.length === 0 ? 'Waiting for the agent…' : 'Looking for the answer…'}
        </p>
        <Steps steps={steps} />
      </div>
    )
  }
  if (error) {
    return (
      <p className="rounded-lg border border-bad/30 bg-bad-soft px-4 py-3">
        This question couldn't be answered. {error}
      </p>
    )
  }
  return (
    <>
      {points.length > 0 && <Points points={points} selected={selected} onSelect={onSelect} />}
      {points.length === 0 && (
        <p>
          {leftOut
            ? "The agent's answer couldn't be proven with a quote, so it isn't shown."
            : 'The agent found nothing in this filing that answers this.'}
        </p>
      )}
      {points.length > 0 && leftOut > 0 && (
        <p className="mt-2 text-sm">
          {leftOut === 1 ? '1 statement was' : `${leftOut} statements were`} left out, because the
          filing doesn't prove {leftOut === 1 ? 'it' : 'them'}.
        </p>
      )}
      <details className="mt-2 text-sm">
        <summary className="inline-flex min-h-11 cursor-pointer items-center underline underline-offset-4">
          How the agent got there
        </summary>
        <Steps steps={steps} />
      </details>
    </>
  )
}

/** Proven statements. Each opens its place in the PDF. */
export function Points({ points, selected, onSelect }) {
  return (
    <ul className="divide-y divide-line overflow-hidden rounded-lg border border-line">
      {points.map((point) => (
        <li key={point.text}>
          <button
            type="button"
            aria-pressed={point === selected}
            onClick={() => onSelect(point)}
            className="block w-full cursor-pointer px-4 py-3 text-left -outline-offset-2 wrap-anywhere hover:bg-panel aria-pressed:bg-panel aria-pressed:shadow-[inset_4px_0_0_var(--color-ink)]"
          >
            <span className="block">{point.text}</span>
            {point.doubt && <Doubt>{point.doubt}</Doubt>}
            <span className="mt-2 block border-l-2 border-line pl-3 text-sm text-muted">
              “{point.quote}”
            </span>
            <span className="mt-1 block text-sm underline underline-offset-4">
              Page {point.page}
            </span>
          </button>
        </li>
      ))}
    </ul>
  )
}

export function Doubt({ children }) {
  return (
    <span className="mt-1 flex gap-1.5 text-sm">
      <span aria-hidden="true">
        <StatusMark ok="check" />
      </span>
      <span className="mt-0.5">The critic doubts this: {children}</span>
    </span>
  )
}

export const Steps = ({ steps }) => (
  <ol className="mt-1 space-y-1 text-sm wrap-anywhere">
    {steps.map((step, index) => (
      <li key={index}>{step}</li>
    ))}
  </ol>
)
