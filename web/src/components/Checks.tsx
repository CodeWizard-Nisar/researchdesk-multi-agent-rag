import type { Claim, Review } from '../api/types'

const VERDICT = {
  supported: { label: 'Supported', tone: 'good' },
  unsupported: { label: 'Unsupported', tone: 'warn' },
  contradicted: { label: 'Contradicted', tone: 'bad' },
} as const

interface Props {
  claims: Claim[]
  reviews: Review[]
  onCite: (id: string) => void
}

/** The answer's claims, each with its sources and the last review's verdict on it. */
export function Checks({ claims, reviews, onCite }: Props) {
  const last = reviews.at(-1)
  const checks = new Map(last?.checks.map((c) => [c.claim, c]))
  return (
    <ol className="claims">
      {claims.map((claim, i) => {
        const check = checks.get(i + 1)
        const verdict = check ? VERDICT[check.verdict] : null
        return (
          <li key={i} className="claim">
            <div className="claim-head">
              <span className="claim-text">{claim.text}</span>
              {verdict && <span className={`tag tag-${verdict.tone}`}>{verdict.label}</span>}
            </div>
            <div className="claim-sources">
              {claim.source_ids.map((id) => (
                <button key={id} type="button" className="cite" onClick={() => onCite(id)}>
                  {id}
                </button>
              ))}
            </div>
            {check?.note && <p className="claim-note">{check.note}</p>}
          </li>
        )
      })}
    </ol>
  )
}

/** Every review in order: the first one's fixes explain what the revision changed. */
export function Reviews({ reviews }: { reviews: Review[] }) {
  return (
    <div className="reviews">
      {reviews.map((review, i) => (
        <section key={i} className="review">
          <h4>
            {reviews.length > 1 ? (i === 0 ? 'First review' : 'Second review') : 'Review'}
            <span className={`tag tag-${review.verdict === 'approve' ? 'good' : 'warn'}`}>
              {review.verdict === 'approve' ? 'Approved' : 'Sent back'}
            </span>
          </h4>
          <p>{review.summary}</p>
          {review.fixes.length > 0 && (
            <>
              <p className="muted small">Fixes asked for:</p>
              <ul>
                {review.fixes.map((fix, j) => (
                  <li key={j}>{fix}</li>
                ))}
              </ul>
            </>
          )}
        </section>
      ))}
    </div>
  )
}
