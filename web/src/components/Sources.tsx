import type { Source } from '../api/types'

interface Props {
  sources: Source[]
  active: string | null
  onToggle: (id: string, open: boolean) => void
}

// Records are JSON from the internal API; show them as such.
function pretty(text: string): string {
  try {
    return JSON.stringify(JSON.parse(text), null, 2)
  } catch {
    return text
  }
}

export function Sources({ sources, active, onToggle }: Props) {
  return (
    <ul className="sources">
      {sources.map((source) => (
        <li key={source.id} id={`source-${source.id}`} className={source.id === active ? 'source active' : 'source'}>
          <details
            open={source.id === active}
            onToggle={(e) => onToggle(source.id, (e.currentTarget as HTMLDetailsElement).open)}
          >
            <summary>
              <span className={`cite cite-${source.kind}`}>{source.id}</span>
              <span className="source-kind">{source.kind === 'document' ? 'Document' : 'Record'}</span>
              <span className="source-label">{source.label}</span>
            </summary>
            <pre className={source.kind === 'record' ? 'source-text code' : 'source-text'}>
              {source.kind === 'record' ? pretty(source.text) : source.text}
            </pre>
          </details>
        </li>
      ))}
    </ul>
  )
}
