// Turns an answer's text into blocks to render: paragraphs and lists, with **bold** and the
// source ids the Research agent puts in square brackets, e.g. "30 days [D2, R1]".

export type Inline = { kind: 'text'; text: string } | { kind: 'strong'; text: string } | { kind: 'cite'; ids: string[] }

export type Block = { kind: 'p'; lines: Inline[][] } | { kind: 'ul' | 'ol'; items: Inline[][] }

// The same pattern the agents' schemas check: [D1], [R2], [D1, R2].
const CITATION = /\[((?:[DR]\d+)(?:\s*,\s*[DR]\d+)*)\]/g
const BOLD = /\*\*(.+?)\*\*/g
const BULLET = /^\s*[-*•]\s+(.*)$/
const NUMBERED = /^\s*\d+[.)]\s+(.*)$/

function withBold(text: string): Inline[] {
  const out: Inline[] = []
  let last = 0
  for (const match of text.matchAll(BOLD)) {
    if (match.index > last) out.push({ kind: 'text', text: text.slice(last, match.index) })
    out.push({ kind: 'strong', text: match[1] })
    last = match.index + match[0].length
  }
  if (last < text.length) out.push({ kind: 'text', text: text.slice(last) })
  return out
}

export function parseInline(text: string): Inline[] {
  const out: Inline[] = []
  let last = 0
  for (const match of text.matchAll(CITATION)) {
    // "30 days [D2]." : drop the space before a citation, so it sits against its statement.
    const before = text.slice(last, match.index).replace(/\s+$/, '')
    if (before) out.push(...withBold(before))
    out.push({ kind: 'cite', ids: match[1].split(',').map((id) => id.trim()) })
    last = match.index + match[0].length
  }
  if (last < text.length) out.push(...withBold(text.slice(last)))
  return out
}

export function parseAnswer(answer: string): Block[] {
  const blocks: Block[] = []
  for (const line of answer.replace(/\r\n?/g, '\n').split('\n')) {
    const bullet = BULLET.exec(line)
    const numbered = bullet ? null : NUMBERED.exec(line)
    const previous = blocks.at(-1)
    if (bullet || numbered) {
      const kind = bullet ? 'ul' : 'ol'
      const item = parseInline((bullet ?? numbered)![1])
      if (previous?.kind === kind) previous.items.push(item)
      else blocks.push({ kind, items: [item] })
    } else if (line.trim() === '') {
      blocks.push({ kind: 'p', lines: [] }) // a paragraph break; empty ones are dropped below
    } else if (previous?.kind === 'p') {
      previous.lines.push(parseInline(line.trim()))
    } else {
      blocks.push({ kind: 'p', lines: [parseInline(line.trim())] })
    }
  }
  return blocks.filter((b) => (b.kind === 'p' ? b.lines.length > 0 : true))
}

/** Every source id the answer cites, in order of first mention. */
export function citedIds(answer: string): string[] {
  const ids = [...answer.matchAll(CITATION)].flatMap((m) => m[1].split(',').map((id) => id.trim()))
  return [...new Set(ids)]
}
