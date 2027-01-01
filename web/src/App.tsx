import { useCallback, useState } from 'react'
import { AskPage } from './components/AskPage'
import { Header, TokenBar } from './components/Header'
import { RunPage } from './components/RunPage'
import { Sidebar } from './components/Sidebar'
import { navigate, runHref, useHealth, useRecentRuns, useRoute } from './hooks'

export default function App() {
  const route = useRoute()
  const health = useHealth()
  const runs = useRecentRuns()
  const [needsToken, setNeedsToken] = useState(false)
  const refreshRuns = runs.refresh
  const onAuthError = useCallback(() => setNeedsToken(true), [])
  const unauthorized = needsToken || runs.error?.status === 401

  return (
    <div className="app">
      <Header health={health.data} error={health.error} />
      {unauthorized && (
        <TokenBar
          onSaved={() => {
            setNeedsToken(false)
            refreshRuns()
            // Reopen the current page with the token.
            window.dispatchEvent(new HashChangeEvent('hashchange'))
          }}
        />
      )}
      <div className="layout">
        <Sidebar runs={runs.data} error={runs.error} currentId={route.page === 'run' ? route.id : null} />
        <main>
          {route.page === 'run' ? (
            <RunPage key={route.id} id={route.id} onFinished={refreshRuns} onAuthError={onAuthError} />
          ) : (
            <AskPage
              health={health.data}
              onAuthError={onAuthError}
              onAsked={(run) => {
                refreshRuns()
                navigate(runHref(run.id))
              }}
            />
          )}
        </main>
      </div>
    </div>
  )
}
