// Words for statuses, stages and tool calls, and formats for money and time.
import type { RunStatus, Stage } from '../api/types'
import type { ToolCall } from './timeline'

export type Tone = 'neutral' | 'info' | 'good' | 'warn' | 'bad'

export const STATUS: Record<RunStatus, { label: string; tone: Tone }> = {
  queued: { label: 'Waiting', tone: 'neutral' },
  running: { label: 'Working', tone: 'info' },
  approved: { label: 'Approved', tone: 'good' },
  approved_after_revision: { label: 'Approved after a revision', tone: 'good' },
  not_approved: { label: 'Not approved', tone: 'warn' },
  failed: { label: 'Failed', tone: 'bad' },
  interrupted: { label: 'Interrupted', tone: 'warn' },
}

export const STAGE: Record<Stage, { label: string; description: string }> = {
  research: {
    label: 'Research',
    description: 'The Research agent searches the documents and looks up live records.',
  },
  review: {
    label: 'Review',
    description: 'The QA Reviewer checks every claim against the sources it cites.',
  },
  revision: {
    label: 'Revision',
    description: 'The Research agent makes the fixes the reviewer asked for.',
  },
  second_review: {
    label: 'Second review',
    description: 'The QA Reviewer checks the revised answer.',
  },
}

const str = (value: unknown): string | undefined =>
  typeof value === 'string' || typeof value === 'number' ? String(value) : undefined

const list = (value: unknown): string[] => (Array.isArray(value) ? value.map(String) : [])

function searchFilters(input: Record<string, unknown>): string[] {
  const filters: string[] = []
  if (input.current_only === true) filters.push('current versions only')
  const before = str(input.effective_on_or_before)
  if (before) filters.push(`in force on ${before}`)
  const after = str(input.effective_on_or_after)
  if (after) filters.push(`effective from ${after}`)
  for (const name of ['department', 'doc_type', 'product', 'confidentiality']) {
    const values = list(input[name])
    if (values.length) filters.push(values.join(', '))
  }
  return filters
}

export interface CallText {
  title: string
  subtitle?: string
}

export function describeCall(call: ToolCall): CallText {
  const input = call.input
  const on = str(input.on_date)
  const onText = on ? ` on ${on}` : ''
  switch (call.tool) {
    case 'search_documents': {
      const filters = searchFilters(input)
      return {
        title: 'Searched the documents',
        subtitle: `“${str(input.query) ?? ''}”${filters.length ? ` · ${filters.join(' · ')}` : ''}`,
      }
    }
    case 'get_order_status':
      return { title: `Looked up order ${str(input.order_id) ?? ''}`.trim() }
    case 'get_customer_tier':
      return { title: `Looked up the tier of customer ${str(input.customer_id) ?? ''}${onText}` }
    case 'get_product_price':
      return { title: `Looked up the price of ${str(input.sku) ?? 'a product'}${onText}` }
    case 'get_sla': {
      const who = str(input.customer_id) ? `customer ${str(input.customer_id)}` : `the ${str(input.tier) ?? ''} tier`
      return { title: `Looked up the support terms for ${who}` }
    }
    case 'submit_answer':
      return { title: 'Submitted a draft answer' }
    case 'submit_review': {
      const verdict = str(input.verdict)
      return { title: verdict === 'approve' ? 'Approved the answer' : verdict === 'revise' ? 'Asked for a revision' : 'Submitted the review' }
    }
    default:
      return { title: call.tool.replaceAll('_', ' ') }
  }
}

export function describeOutcome(call: ToolCall): string | null {
  if (call.state === 'running') return null
  if (call.state === 'error') return call.detail ?? 'No answer came back.'
  if (call.tool.startsWith('submit_')) return call.tool === 'submit_answer' ? 'Accepted' : null
  if (!call.detail) return call.tool === 'search_documents' ? 'Nothing matched' : null
  return call.detail
}

export function formatCost(cents: number | null | undefined): string | null {
  if (cents == null) return null
  return cents < 1 ? 'under $0.01' : `$${(cents / 100).toFixed(2)}`
}

export function formatDuration(from: string | null | undefined, to: string | null | undefined): string | null {
  if (!from || !to) return null
  const seconds = Math.max(0, Math.round((Date.parse(to) - Date.parse(from)) / 1000))
  if (seconds < 60) return `${seconds}s`
  const minutes = Math.floor(seconds / 60)
  return `${minutes}m ${String(seconds % 60).padStart(2, '0')}s`
}

const relative = new Intl.RelativeTimeFormat(undefined, { numeric: 'auto' })

export function formatWhen(iso: string, now: number = Date.now()): string {
  const seconds = Math.round((Date.parse(iso) - now) / 1000)
  const abs = Math.abs(seconds)
  if (abs < 45) return 'just now'
  if (abs < 3600) return relative.format(Math.round(seconds / 60), 'minute')
  if (abs < 86400) return relative.format(Math.round(seconds / 3600), 'hour')
  if (abs < 7 * 86400) return relative.format(Math.round(seconds / 86400), 'day')
  return new Date(iso).toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' })
}

export function formatTime(iso: string): string {
  return new Date(iso).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })
}
