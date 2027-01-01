// Follows a run's events stream. This reads server-sent events with fetch instead of EventSource,
// because EventSource cannot send the Authorization header that API_TOKEN needs.
import { API_URL, ApiError, authHeaders, errorFrom } from './client'
import type { Run, RunEvent } from './types'

export interface SseMessage {
  event: string
  data: string
  id?: string
}

// Parses an event stream (https://html.spec.whatwg.org/multipage/server-sent-events.html):
// fields up to a blank line make one message; lines starting with ':' are comments (keep-alive pings).
export async function* readSse(body: ReadableStream<Uint8Array>): AsyncGenerator<SseMessage> {
  const reader = body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  let event = ''
  let data: string[] = []
  let id: string | undefined

  const take = (line: string): SseMessage | undefined => {
    if (line === '') {
      const message = data.length ? { event: event || 'message', data: data.join('\n'), id } : undefined
      event = ''
      data = []
      id = undefined
      return message
    }
    if (line.startsWith(':')) return undefined
    const colon = line.indexOf(':')
    const field = colon === -1 ? line : line.slice(0, colon)
    let value = colon === -1 ? '' : line.slice(colon + 1)
    if (value.startsWith(' ')) value = value.slice(1)
    if (field === 'event') event = value
    else if (field === 'data') data.push(value)
    else if (field === 'id' && !value.includes('\0')) id = value
    return undefined
  }

  try {
    for (;;) {
      const { done, value } = await reader.read()
      if (done) break
      buffer += decoder.decode(value, { stream: true })
      // A '\r' at the very end may be the first half of '\r\n': wait for the next chunk.
      const lines = buffer.split(/\r\n|\r(?!$)|\n/)
      buffer = lines.pop() ?? ''
      for (const line of lines) {
        const message = take(line)
        if (message) yield message
      }
    }
  } finally {
    reader.releaseLock()
  }
  // A message not ended by a blank line is dropped, as the spec says.
}

export type Connection = 'connecting' | 'live' | 'reconnecting'

export interface FollowOptions {
  onEvent: (event: RunEvent) => void
  onResult: (run: Run) => void
  onConnection?: (state: Connection) => void
  /** Resume after this seq. */
  after?: number
  signal: AbortSignal
  /** Waits before each reconnect; the last one repeats. */
  retryDelaysMs?: number[]
  fetchImpl?: typeof fetch
}

const sleep = (ms: number, signal: AbortSignal) =>
  new Promise<void>((resolve) => {
    if (signal.aborted) return resolve()
    const timer = setTimeout(resolve, ms)
    signal.addEventListener('abort', () => (clearTimeout(timer), resolve()), { once: true })
  })

/** Streams a run's events until its `result` event. Reconnects after a dropped connection,
 *  sending the last seq as Last-Event-ID so nothing is repeated or missed. An API error
 *  (401, 404) is thrown; so is nothing when the signal aborts, which just stops. */
export async function followRun(runId: string, options: FollowOptions): Promise<void> {
  const { onEvent, onResult, onConnection, signal } = options
  const retryDelays = options.retryDelaysMs ?? [1000, 2000, 5000, 10000]
  const doFetch = options.fetchImpl ?? fetch
  let lastSeq = options.after ?? 0
  let failures = 0

  onConnection?.('connecting')
  while (!signal.aborted) {
    let response: Response | undefined
    try {
      response = await doFetch(`${API_URL}/api/runs/${encodeURIComponent(runId)}/events`, {
        headers: {
          Accept: 'text/event-stream',
          ...authHeaders(),
          ...(lastSeq > 0 ? { 'Last-Event-ID': String(lastSeq) } : {}),
        },
        signal,
        cache: 'no-store',
      })
    } catch {
      response = undefined // network error: retry below
    }
    if (signal.aborted) return
    if (response && !response.ok) {
      const error = await errorFrom(response)
      // The server restarting or a proxy in between: try again. Anything else is final.
      if (response.status < 500) throw error
    } else if (response?.body) {
      onConnection?.('live')
      failures = 0
      try {
        for await (const message of readSse(response.body)) {
          if (message.event === 'result') {
            onResult(JSON.parse(message.data) as Run)
            return
          }
          const event = JSON.parse(message.data) as RunEvent
          if (event.seq > lastSeq) {
            lastSeq = event.seq
            onEvent(event)
          }
        }
      } catch (error) {
        if (signal.aborted) return
        if (error instanceof SyntaxError) throw new ApiError(0, 'bad_stream', 'The events stream sent invalid data.')
        // the connection dropped mid-stream: retry below
      }
    }
    if (signal.aborted) return
    onConnection?.('reconnecting')
    await sleep(retryDelays[Math.min(failures, retryDelays.length - 1)], signal)
    failures += 1
  }
}
