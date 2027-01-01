import { useState } from 'react'
import { getToken, setToken } from '../api/client'
import type { ApiError } from '../api/client'
import type { Health } from '../api/types'

function Dot({ ok, label, title }: { ok: boolean; label: string; title: string }) {
  return (
    <span className="health-item" title={title}>
      <span className={ok ? 'dot dot-ok' : 'dot dot-bad'} aria-hidden />
      {label}
    </span>
  )
}

export function Header({ health, error }: { health: Health | null; error: ApiError | null }) {
  return (
    <header className="topbar">
      <a href="#/" className="brand">
        <span className="brand-mark" aria-hidden>
          R
        </span>
        <span>
          ResearchDesk <span className="muted">· Halvora</span>
        </span>
      </a>
      <div className="health" aria-label="Service status">
        {error && error.status !== 401 ? (
          <Dot ok={false} label="API unreachable" title={error.message} />
        ) : health ? (
          <>
            <Dot
              ok={health.agents_ready}
              label={health.agents_ready ? 'Agents ready' : 'Agents not set up'}
              title={`Research: ${health.research_model} · Reviewer: ${health.reviewer_model}`}
            />
            <Dot
              ok={health.mcp_reachable}
              label={health.mcp_reachable ? 'Internal API' : 'Internal API down'}
              title="The MCP server for orders, customers and prices"
            />
            <span className="health-item muted" title="Where the documents are searched">
              {health.vector_store}
            </span>
          </>
        ) : null}
      </div>
    </header>
  )
}

/** Shown when the API asks for a token (API_TOKEN is set on the server). */
export function TokenBar({ onSaved }: { onSaved: () => void }) {
  const [value, setValue] = useState(getToken())
  return (
    <form
      className="token-bar"
      onSubmit={(e) => {
        e.preventDefault()
        setToken(value.trim())
        onSaved()
      }}
    >
      <label htmlFor="token">This API needs a token (its API_TOKEN):</label>
      <input
        id="token"
        type="password"
        autoComplete="off"
        value={value}
        onChange={(e) => setValue(e.target.value)}
      />
      <button type="submit" className="primary">
        Save
      </button>
    </form>
  )
}
