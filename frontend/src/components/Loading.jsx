/** Grey bars where the content will be. `children` says the same to screen readers. */
export function Loading({ children = 'Loading…' }) {
  return (
    <div role="status">
      <span className="sr-only">{children}</span>
      <div aria-hidden="true" className="space-y-3 motion-safe:animate-pulse">
        {['w-1/3', 'w-full', 'w-full', 'w-2/3'].map((width, index) => (
          <div key={index} className={`h-11 rounded-md bg-line/60 ${width}`} />
        ))}
      </div>
    </div>
  )
}
