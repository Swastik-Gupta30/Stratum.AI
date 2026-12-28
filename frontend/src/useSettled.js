import { useEffect, useState } from 'react'

/** The value once it has stopped changing, so typing "1800" asks the server once. */
export function useSettled(value, milliseconds) {
  const [settled, setSettled] = useState(value)
  useEffect(() => {
    const timer = setTimeout(() => setSettled(value), milliseconds)
    return () => clearTimeout(timer)
  }, [value, milliseconds])
  return settled
}
