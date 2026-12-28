/** Class names for controls that look the same everywhere. */
const base = 'min-h-11 cursor-pointer rounded-md px-4 font-semibold disabled:cursor-default disabled:opacity-60'

export const button = {
  main: `${base} bg-ink text-page`,
  plain: `${base} border border-control`,
  danger: `${base} border border-bad text-bad`,
}

export const input =
  'h-11 w-full min-w-0 rounded-md border border-control bg-page px-3 aria-invalid:border-bad disabled:opacity-60'
