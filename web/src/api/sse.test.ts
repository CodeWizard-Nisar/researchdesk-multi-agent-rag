import { beforeEach, describe, expect, it, vi } from 'vitest'
import { FINISHED_RUN, event, resetSeq, sse, streamResponse } from '../test/fixtures'
import { ApiError, setToken } from './client'
import { followRun, readSse, type SseMessage } from './sse'
import type { Run, RunEvent } from './types'

async function collect(chunks: string[]): Promise<SseMessage[]> {
  const out: SseMessage[] = []
  for await (const message of readSse(streamResponse(chunks).body!)) out.push(message)
  return out
}

describe('readSse', () => {
  it('reads messages split anywhere across chunks', async () => {
    const text = 'id: 1\nevent: status\ndata: {"a":1}\n\n: ping\n\nevent: result\ndata: {"b":2}\n\n'
    const whole = await collect([text])
    const split = await collect(text.split('')) // one character per chunk
    expect(whole).toEqual([
      { event: 'status', data: '{"a":1}', id: '1' },
      { event: 'result', data: '{"b":2}', id: undefined },
    ])
    expect(split).toEqual(whole)
  })

  it('handles CRLF line ends split between chunks, and multi-line data', async () => {
    const messages = await collect(['data: one\r', '\ndata: two\r\n\r', '\n'])
    expect(messages).toEqual([{ event: 'message', data: 'one\ntwo', id: undefined }])
  })

  it('drops a message the stream cut off before its blank line', async () => {
    expect(await collect(['event: status\ndata: {"a":1}\n'])).toEqual([])
  })

  it('decodes multi-byte characters split across chunks', async () => {
    const bytes = new TextEncoder().encode('data: “café”\n\n')
    const body = new ReadableStream<Uint8Array>({
      start(c) {
        c.enqueue(bytes.slice(0, 8)) // inside the opening quote mark
        c.enqueue(bytes.slice(8))
        c.close()
      },
    })
    const out: SseMessage[] = []
    for await (const m of readSse(body)) out.push(m)
    expect(out[0].data).toBe('“café”')
  })
})

describe('followRun', () => {
  beforeEach(() => resetSeq())

  it('reconnects after a drop, resuming after the last event it saw', async () => {
    const first = event({ type: 'status', status: 'running' })
    const second = event({ type: 'stage', stage: 'research' })
    const calls: Array<Record<string, string>> = []
    const responses = [
      // the connection drops after the first event
      streamResponse([sse('status', first, first.seq)]),
      // the server resumes after seq 1 (and would ignore a repeat anyway)
      streamResponse([sse('stage', second, second.seq), sse('result', FINISHED_RUN)]),
    ]
    const fetchImpl = vi.fn(async (_url: RequestInfo | URL, init?: RequestInit) => {
      calls.push(init?.headers as Record<string, string>)
      return responses.shift()!
    })
    const events: RunEvent[] = []
    let result: Run | undefined
    const states: string[] = []

    setToken('secret')
    await followRun('run-1', {
      signal: new AbortController().signal,
      onEvent: (e) => events.push(e),
      onResult: (r) => (result = r),
      onConnection: (s) => states.push(s),
      retryDelaysMs: [0],
      fetchImpl: fetchImpl as unknown as typeof fetch,
    })

    expect(events.map((e) => e.seq)).toEqual([1, 2])
    expect(result?.id).toBe(FINISHED_RUN.id)
    expect(calls[0]['Last-Event-ID']).toBeUndefined()
    expect(calls[1]['Last-Event-ID']).toBe('1')
    expect(calls[0].Authorization).toBe('Bearer secret')
    expect(states).toEqual(['connecting', 'live', 'reconnecting', 'live'])
  })

  it('skips events it has already seen', async () => {
    const a = event({ type: 'status', status: 'running' })
    const fetchImpl = vi.fn(async () =>
      streamResponse([sse('status', a, a.seq), sse('status', a, a.seq), sse('result', FINISHED_RUN)]),
    )
    const events: RunEvent[] = []
    await followRun('run-1', {
      signal: new AbortController().signal,
      onEvent: (e) => events.push(e),
      onResult: () => {},
      fetchImpl: fetchImpl as unknown as typeof fetch,
    })
    expect(events).toHaveLength(1)
  })

  it('throws the API error for an unknown run instead of retrying', async () => {
    const fetchImpl = vi.fn(async () =>
      Response.json({ code: 'run_not_found', message: 'No run with id x.' }, { status: 404 }),
    )
    const error = await followRun('x', {
      signal: new AbortController().signal,
      onEvent: () => {},
      onResult: () => {},
      fetchImpl: fetchImpl as unknown as typeof fetch,
    }).catch((e: unknown) => e)
    expect(error).toBeInstanceOf(ApiError)
    expect((error as ApiError).code).toBe('run_not_found')
    expect(fetchImpl).toHaveBeenCalledTimes(1)
  })

  it('stops quietly when aborted while waiting to reconnect', async () => {
    const controller = new AbortController()
    const fetchImpl = vi.fn(async () => {
      throw new TypeError('network down')
    })
    const done = followRun('run-1', {
      signal: controller.signal,
      onEvent: () => {},
      onResult: () => {},
      onConnection: (s) => s === 'reconnecting' && controller.abort(),
      retryDelaysMs: [60_000],
      fetchImpl: fetchImpl as unknown as typeof fetch,
    })
    await expect(done).resolves.toBeUndefined()
    expect(fetchImpl).toHaveBeenCalledTimes(1)
  })
})
