import { useState } from 'react'
import { ApiError, api } from '../api/client'
import type { Health, Run } from '../api/types'
import { EXAMPLES } from '../lib/examples'
import { Notice } from './common'

interface Props {
  health: Health | null
  onAsked: (run: Run) => void
  onAuthError: (error: ApiError) => void
}

export function AskPage({ health, onAsked, onAuthError }: Props) {
  const [question, setQuestion] = useState('')
  const [sending, setSending] = useState(false)
  const [error, setError] = useState<ApiError | null>(null)
  const trimmed = question.trim()
  const notReady = health !== null && !health.agents_ready

  const submit = async () => {
    if (trimmed.length < 3 || sending) return
    setSending(true)
    setError(null)
    try {
      onAsked(await api.ask(trimmed))
      setQuestion('')
    } catch (e) {
      const err = e instanceof ApiError ? e : new ApiError(0, 'error', String(e))
      if (err.status === 401) onAuthError(err)
      setError(err)
    } finally {
      setSending(false)
    }
  }

  return (
    <div className="page ask">
      <h1>Ask Halvora's knowledge base</h1>
      <p className="lede">
        The Research agent searches policies, guides and playbooks and looks up live orders, customers and prices.
        The QA Reviewer then checks every claim against its sources before the answer comes back.
      </p>

      {notReady && (
        <Notice tone="warn" title="The agents are not set up">
          Run <code>uv run researchdesk-agents setup</code>, then ask again.
        </Notice>
      )}
      {health && !health.mcp_reachable && (
        <Notice tone="warn" title="The internal API is not reachable">
          Questions about orders, customers and prices need it: start <code>halvora-api</code> and{' '}
          <code>halvora-mcp</code> in <code>services/internal-api</code>.
        </Notice>
      )}

      <form
        className="ask-form"
        onSubmit={(e) => {
          e.preventDefault()
          void submit()
        }}
      >
        <label htmlFor="question" className="visually-hidden">
          Your question
        </label>
        <textarea
          id="question"
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) {
              e.preventDefault()
              void submit()
            }
          }}
          placeholder="e.g. Can the customer on order 1077 still return their doorbell?"
          rows={4}
          maxLength={2000}
        />
        <div className="ask-actions">
          <span className="muted small">
            An answer takes a few minutes and spends Claude credits. Ctrl+Enter to send.
          </span>
          <button type="submit" className="primary" disabled={trimmed.length < 3 || sending || notReady}>
            {sending ? 'Sending…' : 'Ask'}
          </button>
        </div>
      </form>

      {error && error.status !== 401 && (
        <Notice tone={error.status === 429 || error.status === 409 ? 'warn' : 'bad'}>{error.message}</Notice>
      )}

      <section className="examples" aria-labelledby="examples-heading">
        <h2 id="examples-heading">Try one of these</h2>
        <ul>
          {EXAMPLES.map((example) => (
            <li key={example}>
              <button type="button" className="example" onClick={() => setQuestion(example)}>
                {example}
              </button>
            </li>
          ))}
        </ul>
      </section>
    </div>
  )
}
