import { useCallback, useEffect, useReducer, useRef, useState, useSyncExternalStore } from 'react'
import { ApiError, api } from './api/client'
import { type Connection, followRun } from './api/sse'
import type { Health, Run, RunEvent, RunSummary } from './api/types'
import { isFinished } from './api/types'

// ---- Routing: #/ is the ask page, #/runs/<id> a run.

export type Route = { page: 'ask' } | { page: 'run'; id: string }

function parseHash(hash: string): Route {
  const match = /^#\/runs\/([^/?#]+)/.exec(hash)
  return match ? { page: 'run', id: decodeURIComponent(match[1]) } : { page: 'ask' }
}

const subscribeHash = (onChange: () => void) => {
  window.addEventListener('hashchange', onChange)
  return () => window.removeEventListener('hashchange', onChange)
}

export function useRoute(): Route {
  const hash = useSyncExternalStore(subscribeHash, () => window.location.hash)
  return parseHash(hash)
}

export const runHref = (id: string) => `#/runs/${encodeURIComponent(id)}`
export const navigate = (href: string) => {
  window.location.hash = href.replace(/^#/, '')
}

// ---- Polling helpers.

function usePolling<T>(load: (signal: AbortSignal) => Promise<T>, intervalMs: number) {
  const [data, setData] = useState<T | null>(null)
  const [error, setError] = useState<ApiError | null>(null)
  const loadRef = useRef(load)
  useEffect(() => {
    loadRef.current = load
  })
  const [tick, setTick] = useState(0)
  const refresh = useCallback(() => setTick((t) => t + 1), [])

  useEffect(() => {
    const controller = new AbortController()
    let timer: ReturnType<typeof setTimeout> | undefined
    const run = async () => {
      try {
        setData(await loadRef.current(controller.signal))
        setError(null)
      } catch (e) {
        if (controller.signal.aborted) return
        setError(e instanceof ApiError ? e : new ApiError(0, 'error', String(e)))
      }
      if (!controller.signal.aborted) timer = setTimeout(run, intervalMs)
    }
    void run()
    return () => {
      controller.abort()
      clearTimeout(timer)
    }
  }, [intervalMs, tick])

  return { data, error, refresh }
}

export const useHealth = () => usePolling<Health>((signal) => api.health(signal), 30_000)
export const useRecentRuns = () => usePolling<RunSummary[]>((signal) => api.runs(50, signal), 15_000)

// ---- One run: its saved state, then its events stream until the answer arrives.

interface RunState {
  run: Run | null
  events: RunEvent[]
  error: ApiError | null
  connection: Connection | 'closed'
}

type RunAction =
  | { type: 'reset' }
  | { type: 'loaded'; run: Run }
  | { type: 'event'; event: RunEvent }
  | { type: 'result'; run: Run }
  | { type: 'connection'; connection: Connection }
  | { type: 'error'; error: ApiError }

const initial: RunState = { run: null, events: [], error: null, connection: 'connecting' }

export function runReducer(state: RunState, action: RunAction): RunState {
  switch (action.type) {
    case 'reset':
      return initial
    case 'loaded':
      return { ...state, run: state.run && isFinished(state.run.status) ? state.run : action.run }
    case 'event': {
      const last = state.events.at(-1)
      if (last && action.event.seq <= last.seq) return state
      const { event } = action
      const run =
        state.run && event.type === 'status' && event.status
          ? { ...state.run, status: event.status as Run['status'], error: event.error ?? state.run.error }
          : state.run
      return { ...state, run, events: [...state.events, event] }
    }
    case 'result':
      return { ...state, run: action.run, connection: 'closed' }
    case 'connection':
      return state.connection === 'closed' ? state : { ...state, connection: action.connection }
    case 'error':
      return { ...state, error: action.error, connection: 'closed' }
  }
}

export function useRun(id: string, onFinished?: () => void) {
  const [state, dispatch] = useReducer(runReducer, initial)
  const onFinishedRef = useRef(onFinished)
  useEffect(() => {
    onFinishedRef.current = onFinished
  })

  useEffect(() => {
    dispatch({ type: 'reset' })
    const controller = new AbortController()
    const { signal } = controller
    const fail = (e: unknown) => {
      if (signal.aborted) return
      dispatch({ type: 'error', error: e instanceof ApiError ? e : new ApiError(0, 'error', String(e)) })
    }
    api
      .run(id, signal)
      .then((run) => !signal.aborted && dispatch({ type: 'loaded', run }))
      .catch(fail)
    followRun(id, {
      signal,
      onEvent: (event) => dispatch({ type: 'event', event }),
      onResult: (run) => {
        dispatch({ type: 'result', run })
        onFinishedRef.current?.() // so the list of runs shows the new status
      },
      onConnection: (connection) => dispatch({ type: 'connection', connection }),
    }).catch(fail)
    return () => controller.abort()
  }, [id])

  return state
}
