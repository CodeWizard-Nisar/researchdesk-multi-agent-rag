import { Fragment } from 'react'
import type { Source } from '../api/types'
import { type Inline, parseAnswer } from '../lib/answer'

interface Props {
  answer: string
  sources: Source[]
  onCite: (id: string) => void
}

function Inlines({ parts, sources, onCite }: { parts: Inline[]; sources: Map<string, Source>; onCite: Props['onCite'] }) {
  return (
    <>
      {parts.map((part, i) => {
        if (part.kind === 'text') return <Fragment key={i}>{part.text}</Fragment>
        if (part.kind === 'strong') return <strong key={i}>{part.text}</strong>
        return (
          <span key={i} className="cites">
            {part.ids.map((id) => {
              const source = sources.get(id)
              return (
                <button
                  key={id}
                  type="button"
                  className={`cite cite-${source?.kind ?? 'unknown'}`}
                  title={source ? source.label : `${id} is not among the sources`}
                  onClick={() => onCite(id)}
                >
                  {id}
                </button>
              )
            })}
          </span>
        )
      })}
    </>
  )
}

export function Answer({ answer, sources, onCite }: Props) {
  const byId = new Map(sources.map((s) => [s.id, s]))
  return (
    <div className="answer">
      {parseAnswer(answer).map((block, i) => {
        if (block.kind === 'p') {
          return (
            <p key={i}>
              {block.lines.map((line, j) => (
                <Fragment key={j}>
                  {j > 0 && <br />}
                  <Inlines parts={line} sources={byId} onCite={onCite} />
                </Fragment>
              ))}
            </p>
          )
        }
        const List = block.kind
        return (
          <List key={i}>
            {block.items.map((item, j) => (
              <li key={j}>
                <Inlines parts={item} sources={byId} onCite={onCite} />
              </li>
            ))}
          </List>
        )
      })}
    </div>
  )
}
