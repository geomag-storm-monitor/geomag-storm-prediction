import { useEffect, useState } from 'react'
import { ApiFailure } from './measurementsApi'

const refreshMs = 60_000
type Load<T> = (url: string, signal: AbortSignal) => Promise<T>
type Phase = 'loading' | 'ready' | 'error'
export type ApiRequestState<T> = {
  phase: Phase
  data?: T
  error?: number | 'network' | 'response'
}

function watchMeasurementRequest<T>(
  url: string, load: Load<T>, poll: boolean,
  onState: (state: ApiRequestState<T>) => void,
) {
  const controller = new AbortController()
  let busy = false
  let data: T | undefined

  async function refresh() {
    if (busy || controller.signal.aborted) return
    busy = true
    onState({ phase: 'loading', data })
    try {
      const result = await load(url, controller.signal)
      if (!controller.signal.aborted) {
        data = result
        onState({ phase: 'ready', data })
      }
    } catch (error) {
      if (!controller.signal.aborted) {
        onState({ phase: 'error', data, error: error instanceof ApiFailure ? error.code : 'network' })
      }
    } finally {
      busy = false
    }
  }

  void refresh()
  const timer = poll ? setInterval(() => { void refresh() }, refreshMs) : undefined
  return () => {
    clearInterval(timer)
    controller.abort()
  }
}

export function useApiMeasurements<T>(url: string, load: Load<T>, poll: boolean) {
  const [stored, setStored] = useState<{ url: string; state: ApiRequestState<T> }>()
  const [attempt, setAttempt] = useState(0)
  const state = stored?.url === url ? stored?.state : undefined

  useEffect(() => {
    return watchMeasurementRequest(url, load, poll, (next) => {
      setStored((previous) => ({
        url,
        state: { ...next, data: next.data ?? (previous?.url === url ? previous.state.data : undefined) },
      }))
    })
  }, [url, load, poll, attempt])

  return { ...state, phase: state?.phase ?? 'loading', retry: () => setAttempt((count) => count + 1) }
}
