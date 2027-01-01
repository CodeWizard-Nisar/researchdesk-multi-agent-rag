import { beforeEach, describe, expect, it } from 'vitest'
import { event, resetSeq } from '../test/fixtures'
import { citedIds, parseAnswer, parseInline } from './answer'
import { describeCall, describeOutcome, formatCost, formatDuration } from './format'
import { buildTimeline } from './timeline'

describe('parseInline', () => {
  it('turns bracketed source ids into citations and keeps them against their statement', () => {
    expect(parseInline('Pro customers get 30 days [D2, R1]. Basic gets 14 [D3].')).toEqual([
      { kind: 'text', text: 'Pro customers get 30 days' },
      { kind: 'cite', ids: ['D2', 'R1'] },
      { kind: 'text', text: '. Basic gets 14' },
      { kind: 'cite', ids: ['D3'] },
      { kind: 'text', text: '.' },
    ])
  })

  it('leaves other brackets and handles bold', () => {
    expect(parseInline('See [the FAQ] and **do not** refund')).toEqual([
      { kind: 'text', text: 'See [the FAQ] and ' },
      { kind: 'strong', text: 'do not' },
      { kind: 'text', text: ' refund' },
    ])
  })
})

describe('parseAnswer', () => {
  it('splits paragraphs and lists', () => {
    const blocks = parseAnswer('First line\nsecond line\n\nSteps:\n1. Check [R1]\n2. Refund\n\n- a\n- b')
    expect(blocks.map((b) => b.kind)).toEqual(['p', 'p', 'ol', 'ul'])
    expect(blocks[0].kind === 'p' && blocks[0].lines).toHaveLength(2)
    expect(blocks[2].kind === 'ol' && blocks[2].items[0]).toEqual([
      { kind: 'text', text: 'Check' },
      { kind: 'cite', ids: ['R1'] },
    ])
  })

  it('lists cited ids once, in order', () => {
    expect(citedIds('a [D2] b [R1, D2] c [D1]')).toEqual(['D2', 'R1', 'D1'])
  })
})

describe('buildTimeline', () => {
  beforeEach(() => resetSeq())

  it('puts sessions and tool calls under their stage and pairs each result with its call', () => {
    const q1 = { query: 'refund window', current_only: true }
    const q2 = { query: 'restocking fee' }
    const events = [
      event({ type: 'status', status: 'running' }),
      event({ type: 'stage', stage: 'research' }),
      event({ type: 'session', role: 'research', session_id: 's1', url: 'https://x/s1' }),
      event({ type: 'tool', tool: 'search_documents', role: 'research', input: q1, status: 'started' }),
      event({ type: 'tool', tool: 'search_documents', role: 'research', input: q2, status: 'started' }),
      // finishes out of order
      event({ type: 'tool', tool: 'search_documents', role: 'research', input: q2, status: 'done', detail: 'D3' }),
      event({ type: 'tool', tool: 'search_documents', role: 'research', input: q1, status: 'done', detail: 'D1, D2' }),
      event({ type: 'stage', stage: 'review' }),
      event({ type: 'tool', tool: 'get_order_status', role: 'reviewer', input: { order_id: 9 }, status: 'started' }),
      event({ type: 'tool', tool: 'get_order_status', role: 'reviewer', input: { order_id: 9 }, status: 'error', detail: 'order_not_found' }),
    ]
    const stages = buildTimeline(events, 'running')
    expect(stages.map((s) => [s.stage, s.state])).toEqual([
      ['research', 'done'],
      ['review', 'active'],
    ])
    expect(stages[0].sessions).toEqual([{ role: 'research', id: 's1', url: 'https://x/s1' }])
    expect(stages[0].tools.map((t) => [t.input.query, t.state, t.detail])).toEqual([
      ['refund window', 'done', 'D1, D2'],
      ['restocking fee', 'done', 'D3'],
    ])
    expect(stages[1].tools[0]).toMatchObject({ state: 'error', detail: 'order_not_found' })
  })

  it('closes the last stage when the run ends, and marks calls that never reported back', () => {
    const events = [
      event({ type: 'stage', stage: 'research' }),
      event({ type: 'tool', tool: 'search_documents', input: { query: 'x' }, status: 'started' }),
      event({ type: 'status', status: 'failed', error: 'timed out' }),
    ]
    const [stage] = buildTimeline(events, 'failed')
    expect(stage.state).toBe('failed')
    expect(stage.endedAt).toBe(events[2].at)
    expect(stage.tools[0].state).toBe('error')
  })
})

describe('format', () => {
  beforeEach(() => resetSeq())

  it('describes tool calls in words', () => {
    const [stage] = buildTimeline(
      [
        event({ type: 'stage', stage: 'research' }),
        event({
          type: 'tool',
          tool: 'search_documents',
          input: { query: 'refunds', effective_on_or_before: '2026-06-01', department: ['support'] },
          status: 'started',
        }),
        event({ type: 'tool', tool: 'get_customer_tier', input: { customer_id: 'C-1050', on_date: '2026-12-20' }, status: 'started' }),
        event({ type: 'tool', tool: 'get_customer_tier', input: { customer_id: 'C-1050', on_date: '2026-12-20' }, status: 'done', detail: 'R2' }),
      ],
      'running',
    )
    const [search, tier] = stage.tools
    expect(describeCall(search)).toEqual({
      title: 'Searched the documents',
      subtitle: '“refunds” · in force on 2026-06-01 · support',
    })
    expect(describeCall(tier).title).toBe('Looked up the tier of customer C-1050 on 2026-12-20')
    expect(describeOutcome(search)).toBeNull()
    expect(describeOutcome(tier)).toBe('R2')
  })

  it('formats cost and duration', () => {
    expect(formatCost(87)).toBe('$0.87')
    expect(formatCost(0)).toBe('under $0.01')
    expect(formatCost(null)).toBeNull()
    expect(formatDuration('2027-01-01T10:00:00Z', '2027-01-01T10:03:05Z')).toBe('3m 05s')
    expect(formatDuration('2027-01-01T10:00:00Z', null)).toBeNull()
  })
})
