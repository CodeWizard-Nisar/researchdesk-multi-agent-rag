// Groups a run's events into its stages, each with its agent sessions and tool calls.
import type { Role, RunEvent, RunStatus, Stage } from '../api/types'
import { isFinished } from '../api/types'

export type CallState = 'running' | 'done' | 'error'
export type StageState = 'active' | 'done' | 'failed' | 'stopped'

export interface ToolCall {
  seq: number
  tool: string
  role: Role | null
  input: Record<string, unknown>
  state: CallState
  /** done: the source ids it returned, e.g. "D1, D2". error: the reason. */
  detail: string | null
  startedAt: string
  endedAt: string | null
}

export interface SessionLink {
  role: Role
  id: string
  url: string | null
}

export interface StageView {
  stage: Stage
  state: StageState
  startedAt: string
  endedAt: string | null
  sessions: SessionLink[]
  tools: ToolCall[]
}

const inputKey = (tool: string | null, input: unknown) => `${tool}\u0000${JSON.stringify(input ?? {})}`

export function buildTimeline(events: RunEvent[], status: RunStatus): StageView[] {
  const stages: StageView[] = []
  // A finished call is matched to the earliest unfinished call of the same tool with the same input.
  const open = new Map<string, ToolCall[]>()
  let finishedAt: string | null = null

  const current = (at: string): StageView => {
    if (!stages.length) {
      stages.push({ stage: 'research', state: 'active', startedAt: at, endedAt: null, sessions: [], tools: [] })
    }
    return stages[stages.length - 1]
  }

  for (const event of events) {
    if (event.type === 'stage' && event.stage) {
      const previous = stages.at(-1)
      if (previous) {
        previous.state = 'done'
        previous.endedAt = event.at
      }
      stages.push({ stage: event.stage, state: 'active', startedAt: event.at, endedAt: null, sessions: [], tools: [] })
    } else if (event.type === 'session' && event.role && event.session_id) {
      current(event.at).sessions.push({ role: event.role, id: event.session_id, url: event.url })
    } else if (event.type === 'tool' && event.tool) {
      const key = inputKey(event.tool, event.input)
      if (event.status === 'started') {
        const call: ToolCall = {
          seq: event.seq,
          tool: event.tool,
          role: event.role,
          input: event.input ?? {},
          state: 'running',
          detail: null,
          startedAt: event.at,
          endedAt: null,
        }
        current(event.at).tools.push(call)
        open.set(key, [...(open.get(key) ?? []), call])
      } else {
        const call = open.get(key)?.shift()
        if (call) {
          call.state = event.status === 'error' ? 'error' : 'done'
          call.detail = event.detail
          call.endedAt = event.at
        }
      }
    } else if (event.type === 'status' && event.status && isFinished(event.status as RunStatus)) {
      finishedAt = event.at
    }
  }

  if (isFinished(status)) {
    const last = stages.at(-1)
    if (last && last.state === 'active') {
      last.state = status === 'failed' ? 'failed' : status === 'interrupted' ? 'stopped' : 'done'
      last.endedAt = finishedAt
    }
    // Calls still open when the run ended never reported back.
    for (const stage of stages) {
      for (const call of stage.tools) if (call.state === 'running') call.state = 'error'
    }
  }
  return stages
}
