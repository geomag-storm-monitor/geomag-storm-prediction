import { useEffect, useState } from 'react'
import { ApiFailure } from './measurementsApi'

const refreshMs = 60_000
const timeoutMs = 10_000
type Load<T> = (url: string, signal: AbortSignal) => Promise<T>
type Phase = 'loading' | 'ready' | 'error'
export type ApiRequestState<T> = {
  phase: Phase
  data?: T
  receivedAt?: number
  error?: number | 'network' | 'response' | 'timeout'
}

function watchMeasurementRequest<T>(
  url: string, load: Load<T>, poll: boolean,
  onState: (state: ApiRequestState<T>) => void,
) {
  let stopped = false
  let cancelRequest: (() => void) | undefined

  async function refresh() {
    if (stopped || cancelRequest) return
    const controller = new AbortController()
    let timer: ReturnType<typeof setTimeout> | undefined
    let timedOut = false
    cancelRequest = () => {
      clearTimeout(timer)
      controller.abort()
    }
    onState({ phase: 'loading' })
    try {
      const deadline = new Promise<never>((_, reject) => {
        timer = setTimeout(() => {
          timedOut = true
          reject(new Error('Measurement request timed out'))
          controller.abort()
        }, timeoutMs)
      })
      const data = await Promise.race([load(url, controller.signal), deadline])
      if (!stopped) onState({ phase: 'ready', data, receivedAt: performance.now() })
    } catch (error) {
      if (!stopped) {
        const code = error instanceof ApiFailure ? error.code : 'network'
        onState({ phase: 'error', error: timedOut ? 'timeout' : code })
      }
    } finally {
      clearTimeout(timer)
      cancelRequest = undefined
    }
  }

  void refresh()
  const timer = poll ? setInterval(() => { void refresh() }, refreshMs) : undefined
  return () => {
    clearInterval(timer)
    stopped = true
    cancelRequest?.()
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
        state: { ...(previous?.url === url && { data: previous.state.data, receivedAt: previous.state.receivedAt }), ...next },
      }))
    })
  }, [url, load, poll, attempt])

  return { ...state, phase: state?.phase ?? 'loading', retry: () => setAttempt((count) => count + 1) }
}
