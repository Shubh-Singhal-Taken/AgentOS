/** Load data from the backend and keep it fresh. nextDelay decides when to load again (null stops polling). */
import { useCallback, useEffect, useRef, useState } from 'react'
import type { ApiResult } from '../../../shared/api'
import { describeError, errorMessage } from './api'

export interface Polled<T> {
  data: T | null
  error: string | null
  loading: boolean
  reload: () => void
}

interface PolledState<T> {
  key: string
  data: T | null
  error: string | null
  loading: boolean
}

export function usePolled<T>(
  fetcher: () => Promise<ApiResult<T>>,
  key: string,
  nextDelay: (data: T | null) => number | null
): Polled<T> {
  const [state, setState] = useState<PolledState<T>>({ key, data: null, error: null, loading: true })
  const [tick, setTick] = useState(0)
  const fetcherRef = useRef(fetcher)
  const delayRef = useRef(nextDelay)
  fetcherRef.current = fetcher
  delayRef.current = nextDelay

  useEffect(() => {
    let cancelled = false
    let timer: number | undefined
    let last: T | null = null

    async function load(): Promise<void> {
      try {
        const result = await fetcherRef.current()
        if (cancelled) return
        if (result.ok && result.data !== undefined) {
          last = result.data
          setState({ key, data: result.data, error: null, loading: false })
        } else {
          setState((s) => ({ ...s, key, error: errorMessage(result, 'Could not load.'), loading: false }))
        }
      } catch (error: unknown) {
        if (cancelled) return
        setState((s) => ({ ...s, key, error: describeError(error), loading: false }))
      }
      const delay = delayRef.current(last)
      if (!cancelled && delay !== null) timer = window.setTimeout(() => void load(), delay)
    }

    void load()
    return () => {
      cancelled = true
      if (timer !== undefined) window.clearTimeout(timer)
    }
  }, [key, tick])

  const reload = useCallback(() => setTick((t) => t + 1), [])
  // Never show the previous key's data while the new key loads.
  const current = state.key === key ? state : { key, data: null, error: null, loading: true }
  return { data: current.data, error: current.error, loading: current.loading, reload }
}
