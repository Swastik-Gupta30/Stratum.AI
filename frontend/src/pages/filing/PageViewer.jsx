import { useEffect, useRef, useState } from 'react'
import { pageImage } from '../../api'

const button =
  'min-h-11 cursor-pointer rounded-md border border-control px-3 font-semibold disabled:cursor-default disabled:opacity-40'

/** One page of the filing as a picture, with the selected term or statement marked on it. */
export function PageViewer({ ref, filing, page, term, onPage }) {
  const [loaded, setLoaded] = useState(null) // { page, ok }
  const [zoomed, setZoomed] = useState(false)
  const frame = useRef(null)
  const valueMark = useRef(null)
  const quoteMark = useRef(null)
  // The marks only appear once the picture they belong to is there.
  const ready = loaded?.page === page
  const marked = ready && loaded.ok && term?.page === page

  useEffect(() => {
    if (!marked) return
    const mark = valueMark.current ?? quoteMark.current
    frame.current.scrollTo({
      top: mark.offsetTop - frame.current.clientHeight / 3,
      left: mark.offsetLeft + mark.offsetWidth / 2 - frame.current.clientWidth / 2,
    })
  }, [marked, term, zoomed])

  function goTo(value) {
    const number = Number(value)
    if (Number.isInteger(number) && number >= 1 && number <= filing.page_count) onPage(number)
  }

  return (
    <section
      ref={ref}
      aria-label="Pages of the filing"
      className="scroll-mt-2 lg:sticky lg:top-6"
    >
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <button
          type="button"
          className={button}
          disabled={page === 1}
          onClick={() => onPage(page - 1)}
        >
          Previous
        </button>
        <form
          onSubmit={(event) => {
            event.preventDefault()
            goTo(new FormData(event.currentTarget).get('page'))
          }}
          className="flex items-center gap-2"
        >
          <label htmlFor="page">Page</label>
          <input
            key={page}
            id="page"
            name="page"
            inputMode="numeric"
            defaultValue={page}
            onBlur={(event) => goTo(event.target.value)}
            className="min-h-11 w-14 rounded-md border border-control bg-page text-center"
          />
          <span>of {filing.page_count}</span>
        </form>
        <button
          type="button"
          className={button}
          disabled={page === filing.page_count}
          onClick={() => onPage(page + 1)}
        >
          Next
        </button>
        <button
          type="button"
          className={`${button} sm:ml-auto`}
          aria-pressed={zoomed}
          onClick={() => setZoomed(!zoomed)}
        >
          {zoomed ? 'Zoom out' : 'Zoom in'}
        </button>
        <a href="#terms" className="flex min-h-11 items-center px-1 underline underline-offset-4 lg:hidden">
          Back to terms
        </a>
      </div>
      <div
        ref={frame}
        tabIndex={0}
        role="group"
        aria-label={`Page ${page}`}
        className="relative h-[75dvh] overflow-auto rounded-lg border border-line bg-panel lg:h-[calc(100dvh-7rem)]"
      >
        <div className={`relative ${zoomed ? 'w-[200%]' : 'w-full'}`}>
          {ready && !loaded.ok ? (
            <p className="p-6">This page couldn't be shown.</p>
          ) : (
            <img
              key={page}
              src={pageImage(filing.id, page)}
              alt={`Page ${page} of ${filing.filename}`}
              onLoad={() => setLoaded({ page, ok: true })}
              onError={() => setLoaded({ page, ok: false })}
              className="block w-full bg-white"
            />
          )}
          {marked && (
            <>
              {term.quote_boxes.map((box, index) => (
                <Mark
                  key={index}
                  box={box}
                  ref={index ? undefined : quoteMark}
                  color="#ffec99"
                  // A statement has no value inside its quote, so the quote gets the name.
                  label={index || term.value_boxes ? undefined : term.quote}
                />
              ))}
              {term.value_boxes?.map((box, index) => (
                <Mark
                  key={index}
                  box={box}
                  ref={index ? undefined : valueMark}
                  color="#ffc94d"
                  label={index ? undefined : term.written}
                />
              ))}
            </>
          )}
        </div>
      </div>
    </section>
  )
}

/** Multiplied with the page like a real marker pen, so the text under it stays black. */
function Mark({ ref, box: [left, top, right, bottom], color, label }) {
  const percent = (value) => `${value * 100}%`
  return (
    <div
      ref={ref}
      {...(label ? { role: 'img', 'aria-label': `Marked: ${label}` } : { 'aria-hidden': true })}
      className="absolute rounded-xs mix-blend-multiply outline-2 outline-(--mark)"
      style={{
        '--mark': color,
        background: color,
        left: percent(left),
        top: percent(top),
        width: percent(right - left),
        height: percent(bottom - top),
      }}
    />
  )
}
