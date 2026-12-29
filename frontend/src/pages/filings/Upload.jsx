import { useState } from 'react'
import { Link, useNavigate } from 'react-router'
import { useUpload } from '../../api'

// The same limits as in backend/caace/pdf.py, which checks them again.
const MAX_MEGABYTES = 25
const MAX_PAGES = 200

async function loadSample() {
  const reply = await fetch('/sample-letter.pdf').catch(() => null)
  if (!reply?.ok) throw new Error("The sample couldn't be loaded.")
  return new File([await reply.blob()], 'sample-letter.pdf', { type: 'application/pdf' })
}

export function Upload() {
  const upload = useUpload()
  const navigate = useNavigate()
  const [dragging, setDragging] = useState(false)
  const [tooLarge, setTooLarge] = useState(false)

  function send(file) {
    if (!file || upload.isPending) return
    upload.reset()
    const large = file.size > MAX_MEGABYTES * 1024 * 1024
    setTooLarge(large)
    if (!large) upload.mutate(file, { onSuccess: ({ id }) => navigate(`/filings/${id}`) })
  }

  function sendSample() {
    setTooLarge(false)
    upload.mutate(loadSample(), {
      onSuccess: ({ id }) => navigate(`/filings/${id}`),
      // Someone was faster: everyone shares the same sample.
      onError: ({ filingId }) => filingId && navigate(`/filings/${filingId}`),
    })
  }

  const error = tooLarge
    ? { message: `This file is too large. The limit is ${MAX_MEGABYTES} MB.` }
    : upload.error

  return (
    <div className="mb-8">
      <div
        onDragOver={(event) => {
          event.preventDefault()
          setDragging(true)
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={(event) => {
          event.preventDefault()
          setDragging(false)
          send(event.dataTransfer.files[0])
        }}
        className={`flex flex-wrap items-center gap-x-5 gap-y-3 rounded-lg border-2 border-dashed p-5 ${dragging ? 'border-ink bg-panel' : 'border-control'}`}
      >
        <label
          className={`inline-flex min-h-11 items-center rounded-md bg-ink px-4 font-semibold text-page has-focus-visible:outline-2 has-focus-visible:outline-offset-2 has-focus-visible:outline-ink ${upload.isPending ? 'opacity-60' : 'cursor-pointer'}`}
        >
          {upload.isPending ? 'Uploading…' : 'Upload a filing'}
          <input
            type="file"
            accept=".pdf,application/pdf"
            disabled={upload.isPending}
            className="sr-only"
            onChange={(event) => {
              send(event.target.files[0])
              event.target.value = '' // so the same file can be chosen again
            }}
          />
        </label>
        <p className="min-w-0 flex-1 basis-60 text-muted">
          The letter of offer of a tender-offer buyback, as a PDF. Up to {MAX_MEGABYTES} MB and{' '}
          {MAX_PAGES} pages.
        </p>
      </div>
      <p className="mt-1 text-muted">
        No letter at hand?{' '}
        <button
          type="button"
          disabled={upload.isPending}
          onClick={sendSample}
          className="min-h-11 cursor-pointer font-semibold text-ink underline underline-offset-4"
        >
          Try the sample
        </button>
        . It is the letter of a made-up company.
      </p>
      {error && (
        <p role="alert" className="mt-3 text-bad">
          {error.message}{' '}
          {error.filingId && (
            <Link
              to={`/filings/${error.filingId}`}
              className="font-semibold underline underline-offset-4"
            >
              Open it
            </Link>
          )}
        </p>
      )}
    </div>
  )
}
