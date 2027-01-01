import { useEffect, useMemo, useState } from 'react'
import type { ApiError } from '../api/client'
import { isFinished } from '../api/types'
import { useRun } from '../hooks'
import { formatCost, formatDuration, formatTime } from '../lib/format'
import { buildTimeline } from '../lib/timeline'
import { Answer } from './Answer'
import { Checks, Reviews } from './Checks'
import { Notice, Spinner, StatusPill } from './common'
import { Sources } from './Sources'
import { Timeline } from './Timeline'

interface Props {
  id: string
  onFinished: () => void
  onAuthError: (error: ApiError) => void
}

export function RunPage({ id, onFinished, onAuthError }: Props) {
  const { run, events, error, connection } = useRun(id, onFinished)
  const [activeSource, setActiveSource] = useState<string | null>(null)
  const stages = useMemo(() => (run ? buildTimeline(events, run.status) : []), [events, run])

  useEffect(() => {
    if (error?.status === 401) onAuthError(error)
  }, [error, onAuthError])

  const cite = (sourceId: string) => {
    setActiveSource(sourceId)
    // After the source opens, bring it into view.
    requestAnimationFrame(() =>
      document.getElementById(`source-${sourceId}`)?.scrollIntoView({ behavior: 'smooth', block: 'nearest' }),
    )
  }

  if (error && !run) {
    return (
      <div className="page">
        <Notice tone="bad" title={error.status === 404 ? 'No such question' : 'Could not load this question'}>
          {error.message}
        </Notice>
      </div>
    )
  }
  if (!run) {
    return (
      <div className="page loading">
        <Spinner label="Loading" />
      </div>
    )
  }

  const finished = isFinished(run.status)
  const cost = formatCost(run.cost_cents)
  const took = formatDuration(run.started_at ?? run.created_at, run.finished_at)
  const research = run.sessions.find((s) => s.role === 'research')

  return (
    <div className="page run">
      <header className="run-head">
        <div className="run-meta">
          <StatusPill status={run.status} />
          <span className="muted small">Asked {formatTime(run.created_at)}</span>
          {took && <span className="muted small">· took {took}</span>}
          {cost && <span className="muted small">· cost {cost}</span>}
          {!finished && connection === 'reconnecting' && (
            <span className="muted small">· connection lost, reconnecting…</span>
          )}
        </div>
        <h1 className="question">{run.question}</h1>
      </header>

      {error && <Notice tone="warn">Live updates stopped: {error.message} Reload the page to try again.</Notice>}

      <div className={finished ? 'run-grid' : 'run-grid running'}>
        <section className="run-main" aria-labelledby="answer-heading">
          {run.status === 'failed' && (
            <Notice tone="bad" title="This question could not be answered">
              {run.error ?? 'The run failed.'}
            </Notice>
          )}
          {run.status === 'interrupted' && (
            <Notice tone="warn" title="Interrupted">
              {run.error ?? 'The server stopped before this question was answered.'}
            </Notice>
          )}
          {run.status === 'not_approved' && (
            <Notice tone="warn" title="The reviewer did not approve this answer">
              It was revised once and still has problems. Read it with the reviewer's findings below.
            </Notice>
          )}

          <div className="card">
            <h2 id="answer-heading">Answer</h2>
            {run.answer ? (
              <Answer answer={run.answer} sources={run.sources} onCite={cite} />
            ) : finished ? (
              <p className="muted">No answer was produced.</p>
            ) : (
              <p className="muted working">
                <Spinner label="Working" /> The agents are working on it. This usually takes a few minutes.
              </p>
            )}
          </div>

          {run.claims.length > 0 && (
            <div className="card">
              <h2>Claims and checks</h2>
              <p className="muted small">Each statement in the answer, the sources it rests on, and the QA Reviewer's verdict.</p>
              <Checks claims={run.claims} reviews={run.reviews} onCite={cite} />
            </div>
          )}

          {run.reviews.length > 0 && (
            <div className="card">
              <h2>Review</h2>
              <Reviews reviews={run.reviews} />
            </div>
          )}

          {run.sources.length > 0 && (
            <div className="card">
              <h2>Sources</h2>
              <Sources
                sources={run.sources}
                active={activeSource}
                onToggle={(sourceId, open) => {
                  if (open) setActiveSource(sourceId)
                  else if (activeSource === sourceId) setActiveSource(null)
                }}
              />
            </div>
          )}
        </section>

        <aside className="run-side" aria-label="Progress">
          <div className="card">
            <h2>Progress</h2>
            <Timeline stages={stages} waiting={run.status === 'queued'} />
            {finished && research && (
              <p className="small console-link">
                Every tool call and message is in the{' '}
                <a href={research.url} target="_blank" rel="noreferrer">
                  Claude Console ↗
                </a>
              </p>
            )}
          </div>
        </aside>
      </div>
    </div>
  )
}
