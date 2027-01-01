import type { Role } from '../api/types'
import { STAGE, describeCall, describeOutcome, formatDuration } from '../lib/format'
import type { StageView, ToolCall } from '../lib/timeline'
import { Spinner } from './common'

const AGENT: Record<Role, string> = { research: 'Research agent', reviewer: 'QA Reviewer' }

function Call({ call }: { call: ToolCall }) {
  const { title, subtitle } = describeCall(call)
  const outcome = describeOutcome(call)
  return (
    <li className={`call call-${call.state}`}>
      <span className="call-icon" aria-hidden>
        {call.state === 'running' ? <Spinner label="running" /> : call.state === 'error' ? '!' : '✓'}
      </span>
      <div className="call-body">
        <div className="call-title">{title}</div>
        {subtitle && <div className="call-subtitle">{subtitle}</div>}
        {outcome && <div className={call.state === 'error' ? 'call-outcome error' : 'call-outcome'}>{outcome}</div>}
      </div>
    </li>
  )
}

export function Timeline({ stages, waiting }: { stages: StageView[]; waiting: boolean }) {
  if (!stages.length) {
    return (
      <p className="muted timeline-empty">
        {waiting ? 'Waiting for a free slot: other questions are being answered.' : 'Starting…'}
      </p>
    )
  }
  return (
    <ol className="timeline">
      {stages.map((stage, i) => {
        const { label, description } = STAGE[stage.stage]
        const duration = formatDuration(stage.startedAt, stage.endedAt)
        return (
          <li key={`${stage.stage}-${i}`} className={`stage stage-${stage.state}`}>
            <div className="stage-marker" aria-hidden>
              {stage.state === 'active' ? <Spinner label="in progress" /> : stage.state === 'done' ? '✓' : '!'}
            </div>
            <div className="stage-body">
              <div className="stage-head">
                <h3>{label}</h3>
                {duration && <span className="muted small">{duration}</span>}
              </div>
              <p className="muted small">{description}</p>
              {stage.sessions.map((s) => (
                <p key={s.id} className="small">
                  {s.url ? (
                    <a href={s.url} target="_blank" rel="noreferrer">
                      {AGENT[s.role]} session in the Claude Console ↗
                    </a>
                  ) : (
                    `${AGENT[s.role]} session ${s.id}`
                  )}
                </p>
              ))}
              {stage.tools.length > 0 && (
                <ul className="calls">
                  {stage.tools.map((call) => (
                    <Call key={call.seq} call={call} />
                  ))}
                </ul>
              )}
            </div>
          </li>
        )
      })}
    </ol>
  )
}
