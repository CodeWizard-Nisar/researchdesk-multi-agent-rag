import type { Run, RunEvent } from '../api/types'

let seq = 0

export function event(fields: Partial<RunEvent> & Pick<RunEvent, 'type'>): RunEvent {
  seq += 1
  return {
    seq: fields.seq ?? seq,
    at: fields.at ?? new Date(Date.UTC(2027, 0, 1, 10, 0, seq)).toISOString(),
    status: null,
    stage: null,
    role: null,
    session_id: null,
    url: null,
    tool: null,
    input: null,
    detail: null,
    error: null,
    ...fields,
  }
}

export function resetSeq(): void {
  seq = 0
}

export const FINISHED_RUN: Run = {
  id: '20270101-100000-abc123',
  question: 'Can the customer on order 1077 still return their doorbell?',
  status: 'approved_after_revision',
  created_at: '2027-01-01T10:00:00Z',
  started_at: '2027-01-01T10:00:01Z',
  finished_at: '2027-01-01T10:03:05Z',
  cost_cents: 87,
  answer:
    'Yes. The doorbell was delivered 12 days ago [R1], and **Basic** terms apply [R2, D1].\n\n- Refunds are allowed within 14 days [D1].',
  claims: [
    { text: 'The doorbell was delivered 12 days ago.', source_ids: ['R1'] },
    { text: 'Basic terms apply.', source_ids: ['R2', 'D1'] },
    { text: 'Refunds are allowed within 14 days.', source_ids: ['D1'] },
  ],
  sources: [
    { id: 'D1', kind: 'document', label: 'Refund policy (v2.0, in force today)', text: 'Basic: 14 days.' },
    { id: 'R1', kind: 'record', label: 'get_order_status(order_id=1077)', text: '{"order_id":1077,"status":"delivered"}' },
    { id: 'R2', kind: 'record', label: 'get_customer_tier(customer_id=C-1050)', text: '{"tier":"Basic"}' },
  ],
  reviews: [
    {
      verdict: 'revise',
      checks: [
        { claim: 1, verdict: 'supported', note: '' },
        { claim: 2, verdict: 'contradicted', note: 'The tier on the delivery date was Basic, not Pro.' },
      ],
      fixes: ['Use the tier on the delivery date.'],
      summary: 'One claim uses today’s tier.',
    },
    {
      verdict: 'approve',
      checks: [
        { claim: 1, verdict: 'supported', note: '' },
        { claim: 2, verdict: 'supported', note: '' },
        { claim: 3, verdict: 'supported', note: '' },
      ],
      fixes: [],
      summary: 'Every claim is supported.',
    },
  ],
  sessions: [
    { role: 'research', id: 'sesn_research', url: 'https://platform.claude.com/workspaces/default/agents/sessions/sesn_research' },
    { role: 'reviewer', id: 'sesn_review', url: 'https://platform.claude.com/workspaces/default/agents/sessions/sesn_review' },
  ],
  error: null,
}

/** A response whose body streams these chunks. */
export function streamResponse(chunks: string[], init: ResponseInit = {}): Response {
  const encoder = new TextEncoder()
  const body = new ReadableStream<Uint8Array>({
    start(controller) {
      for (const chunk of chunks) controller.enqueue(encoder.encode(chunk))
      controller.close()
    },
  })
  return new Response(body, { status: 200, headers: { 'Content-Type': 'text/event-stream' }, ...init })
}

export function sse(name: string, data: unknown, id?: number): string {
  return `${id !== undefined ? `id: ${id}\n` : ''}event: ${name}\ndata: ${JSON.stringify(data)}\n\n`
}
