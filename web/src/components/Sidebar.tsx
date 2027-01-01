import type { ApiError } from '../api/client'
import type { RunSummary } from '../api/types'
import { runHref } from '../hooks'
import { formatWhen } from '../lib/format'
import { StatusPill } from './common'

interface Props {
  runs: RunSummary[] | null
  error: ApiError | null
  currentId: string | null
}

export function Sidebar({ runs, error, currentId }: Props) {
  return (
    <nav className="sidebar" aria-label="Questions">
      <a href="#/" className={currentId === null ? 'new-question current' : 'new-question'}>
        + New question
      </a>
      <h2 className="sidebar-heading">Recent questions</h2>
      {error && error.status !== 401 && <p className="muted small">{error.message}</p>}
      {runs && runs.length === 0 && <p className="muted small">None yet. Ask one to start.</p>}
      <ul className="run-list">
        {runs?.map((run) => (
          <li key={run.id}>
            <a
              href={runHref(run.id)}
              className={run.id === currentId ? 'run-link current' : 'run-link'}
              aria-current={run.id === currentId ? 'page' : undefined}
            >
              <span className="run-link-question">{run.question}</span>
              <span className="run-link-meta">
                <StatusPill status={run.status} />
                <span className="muted small">{formatWhen(run.created_at)}</span>
              </span>
            </a>
          </li>
        ))}
      </ul>
    </nav>
  )
}
