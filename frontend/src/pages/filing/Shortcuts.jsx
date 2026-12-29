import { useEffect, useState } from 'react'
import { Dialog } from '../../components/Dialog'
import { button } from '../../components/looks'

const keys = [
  ['J', 'Next term'],
  ['K', 'Previous term'],
  ['N', 'Next term to check'],
  ['E', 'Edit this term'],
  ['?', 'Show these shortcuts'],
]
const STORED = 'caace-shortcuts'

/**
 * Runs `actions[key]` when someone presses the key outside a field. Single keys can get in the
 * way of speech input, so they can be turned off.
 */
export function Shortcuts({ actions }) {
  const [on, setOn] = useState(() => localStorage.getItem(STORED) !== 'off')
  const [open, setOpen] = useState(false)

  useEffect(() => {
    if (!on) return
    function press(event) {
      if (event.ctrlKey || event.metaKey || event.altKey) return
      if (event.target.closest?.('input, textarea, select, dialog')) return
      const act = event.key === '?' ? () => setOpen(true) : actions[event.key.toLowerCase()]
      if (!act) return
      event.preventDefault() // or the letter ends up in the field that opens
      act()
    }
    window.addEventListener('keydown', press)
    return () => window.removeEventListener('keydown', press)
  }, [on, actions])

  return (
    <>
      <button
        type="button"
        onClick={() => setOpen(true)}
        className="min-h-11 cursor-pointer text-sm underline underline-offset-4 max-lg:hidden"
      >
        Keyboard shortcuts
      </button>
      {open && (
        <Dialog title="Keyboard shortcuts" onClose={() => setOpen(false)}>
          <dl className="mt-4 grid grid-cols-[auto_1fr] items-center gap-x-4 gap-y-2">
            {keys.map(([key, name]) => (
              <div key={key} className="contents">
                <dt>
                  <kbd className="inline-flex size-8 items-center justify-center rounded-md border border-control bg-panel font-sans font-semibold">
                    {key}
                  </kbd>
                </dt>
                <dd>{name}</dd>
              </div>
            ))}
          </dl>
          <label className="mt-4 flex min-h-11 items-center gap-2.5">
            <input
              type="checkbox"
              checked={on}
              onChange={(event) => {
                setOn(event.target.checked)
                localStorage.setItem(STORED, event.target.checked ? 'on' : 'off')
              }}
              className="size-5 accent-ink"
            />
            Use these shortcuts
          </label>
          <button type="button" onClick={() => setOpen(false)} className={`mt-4 ${button.main}`}>
            Close
          </button>
        </Dialog>
      )}
    </>
  )
}
