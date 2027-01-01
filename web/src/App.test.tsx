import { act, fireEvent, render, screen, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import App from './App'
import type { Health, RunSummary } from './api/types'
import { FINISHED_RUN, event, resetSeq, sse, streamResponse } from './test/fixtures'

const HEALTH: Health = {
  status: 'ok',
  agents_ready: true,
  mcp_reachable: true,
  vector_store: 'local',
  research_model: 'claude-opus-5-6',
  reviewer_model: 'claude-sonnet-5-6',
}

const SUMMARY: RunSummary = {
  id: FINISHED_RUN.id,
  question: FINISHED_RUN.question,
  status: FINISHED_RUN.status,
  created_at: FINISHED_RUN.created_at,
  finished_at: FINISHED_RUN.finished_at,
  cost_cents: FINISHED_RUN.cost_cents,
}

function mockApi(routes: Record<string, () => Response>) {
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = new URL(String(input), 'http://localhost')
    const key = `${init?.method ?? 'GET'} ${url.pathname}`
    const route = routes[key]
    if (!route) return Response.json({ code: 'not_mocked', message: key }, { status: 500 })
    return route()
  })
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

beforeEach(() => {
  resetSeq()
  window.location.hash = ''
})

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('App', () => {
  it('shows a finished run: cited answer, checks, reviews, sources and progress', async () => {
    const events = [
      event({ type: 'status', status: 'queued' }),
      event({ type: 'status', status: 'running' }),
      event({ type: 'stage', stage: 'research' }),
      event({ type: 'tool', tool: 'get_order_status', role: 'research', input: { order_id: 1077 }, status: 'started' }),
      event({ type: 'tool', tool: 'get_order_status', role: 'research', input: { order_id: 1077 }, status: 'done', detail: 'R1' }),
      event({ type: 'stage', stage: 'review' }),
      event({ type: 'stage', stage: 'revision' }),
      event({ type: 'stage', stage: 'second_review' }),
      event({ type: 'status', status: 'approved_after_revision' }),
    ]
    mockApi({
      'GET /api/health': () => Response.json(HEALTH),
      'GET /api/runs': () => Response.json([SUMMARY]),
      [`GET /api/runs/${FINISHED_RUN.id}`]: () => Response.json(FINISHED_RUN),
      [`GET /api/runs/${FINISHED_RUN.id}/events`]: () =>
        streamResponse([...events.map((e) => sse(e.type, e, e.seq)), sse('result', FINISHED_RUN)]),
    })
    window.location.hash = `#/runs/${FINISHED_RUN.id}`
    render(<App />)

    expect(await screen.findByRole('heading', { level: 1, name: FINISHED_RUN.question })).toBeInTheDocument()
    expect(screen.getAllByText('Approved after a revision').length).toBeGreaterThan(0)
    expect(screen.getByText(/cost \$0\.87/)).toBeInTheDocument()
    expect(screen.getByText(/took 3m 04s/)).toBeInTheDocument()

    // Progress: four stages, and the tool call in words.
    const progress = screen.getByRole('complementary', { name: 'Progress' })
    for (const stage of ['Research', 'Review', 'Revision', 'Second review']) {
      expect(within(progress).getByRole('heading', { name: stage })).toBeInTheDocument()
    }
    expect(within(progress).getByText('Looked up order 1077')).toBeInTheDocument()

    // The last review's verdicts, and the first review's fixes.
    expect(screen.getAllByText('Supported')).toHaveLength(3)
    expect(screen.getByText('Use the tier on the delivery date.')).toBeInTheDocument()

    // A citation opens its source.
    const answer = screen.getByRole('heading', { name: 'Answer' }).parentElement!
    const d1 = within(answer).getAllByRole('button', { name: 'D1' })[0]
    expect(d1).toHaveAttribute('title', 'Refund policy (v2.0, in force today)')
    const source = document.getElementById('source-D1')!
    expect(source.querySelector('details')).not.toHaveAttribute('open')
    await act(async () => fireEvent.click(d1))
    expect(source.querySelector('details')).toHaveAttribute('open')
    expect(source).toHaveClass('active')
  })

  it('asks a question and opens its run', async () => {
    const queued = { ...FINISHED_RUN, status: 'queued' as const, answer: null, claims: [], sources: [], reviews: [], sessions: [], cost_cents: null, finished_at: null, started_at: null }
    const fetchMock = mockApi({
      'GET /api/health': () => Response.json(HEALTH),
      'GET /api/runs': () => Response.json([]),
      'POST /api/runs': () => Response.json(queued, { status: 202 }),
      [`GET /api/runs/${FINISHED_RUN.id}`]: () => Response.json(queued),
      // The stream stays open: the run is still waiting.
      [`GET /api/runs/${FINISHED_RUN.id}/events`]: () =>
        new Response(new ReadableStream({ start() {} }), { headers: { 'Content-Type': 'text/event-stream' } }),
    })
    render(<App />)

    const ask = screen.getByRole('button', { name: 'Ask' })
    expect(ask).toBeDisabled()
    fireEvent.click(screen.getByRole('button', { name: /order 1077/ }))
    expect(screen.getByLabelText('Your question')).toHaveValue(
      'Can the customer on order 1077 still return their doorbell, and on what terms?',
    )
    await act(async () => fireEvent.click(ask))

    const post = fetchMock.mock.calls.find(([, init]) => init?.method === 'POST')!
    expect(JSON.parse(String(post[1]!.body))).toEqual({
      question: 'Can the customer on order 1077 still return their doorbell, and on what terms?',
    })
    expect(window.location.hash).toBe(`#/runs/${FINISHED_RUN.id}`)
    expect(await screen.findByText(/Waiting for a free slot/)).toBeInTheDocument()
  })

  it('explains when the agents are not set up', async () => {
    mockApi({
      'GET /api/health': () => Response.json({ ...HEALTH, agents_ready: false }),
      'GET /api/runs': () => Response.json([]),
    })
    render(<App />)
    expect(await screen.findByText('The agents are not set up')).toBeInTheDocument()
    fireEvent.change(screen.getByLabelText('Your question'), { target: { value: 'What is the refund window?' } })
    expect(screen.getByRole('button', { name: 'Ask' })).toBeDisabled()
  })

  it('asks for a token when the API requires one', async () => {
    let authorized = false
    mockApi({
      'GET /api/health': () => Response.json(HEALTH),
      'GET /api/runs': () =>
        authorized
          ? Response.json([SUMMARY])
          : Response.json({ code: 'unauthorized', message: 'Send Authorization: Bearer <token>.' }, { status: 401 }),
    })
    render(<App />)
    const input = await screen.findByLabelText(/needs a token/)
    fireEvent.change(input, { target: { value: 's3cret' } })
    authorized = true
    await act(async () => fireEvent.click(screen.getByRole('button', { name: 'Save' })))
    expect(localStorage.getItem('researchdesk.token')).toBe('s3cret')
    expect(await screen.findByRole('link', { name: new RegExp(FINISHED_RUN.question.slice(0, 20)) })).toBeInTheDocument()
    expect(screen.queryByLabelText(/needs a token/)).not.toBeInTheDocument()
  })
})
