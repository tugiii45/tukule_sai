import { useCallback, useEffect, useRef, useState } from 'react'

type FetchError = Error & { status?: number }

/**
 * Fetches now, then again every few seconds while the page is visible.
 * Polling is deliberately simple; swap in WebSockets (Django Channels) when
 * one restaurant's traffic makes a few requests per screen too much.
 * `key` resets the data when the thing being watched changes (another table, say).
 */
export function useLiveData<T>(fetcher: () => Promise<T>, key = '', everyMs = 4000) {
  const [data, setData] = useState<T | null>(null)
  const [error, setError] = useState<FetchError | null>(null)
  const [online, setOnline] = useState(true)
  const fetchRef = useRef(fetcher)
  const seq = useRef(0)

  useEffect(() => {
    fetchRef.current = fetcher
  })

  const reload = useCallback(async () => {
    const mine = ++seq.current
    try {
      const result = await fetchRef.current()
      if (mine !== seq.current) return // a newer request is already in flight
      setData(result)
      setError(null)
      setOnline(true)
    } catch (e) {
      if (mine !== seq.current) return
      const err = e as FetchError
      setError(err)
      if (err.status === 0) setOnline(false)
    }
  }, [])

  useEffect(() => {
    setData(null)
    reload()
    const tick = () => {
      if (document.visibilityState === 'visible') reload()
    }
    const id = window.setInterval(tick, everyMs)
    document.addEventListener('visibilitychange', tick)
    return () => {
      window.clearInterval(id)
      document.removeEventListener('visibilitychange', tick)
    }
  }, [reload, key, everyMs])

  /** Show a result we already have (an action's response) without waiting for the next refresh. */
  const update = useCallback((next: T) => {
    seq.current += 1
    setData(next)
    setError(null)
    setOnline(true)
  }, [])

  return { data, error, online, reload, update }
}
