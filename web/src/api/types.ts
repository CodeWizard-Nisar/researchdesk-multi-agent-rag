// Names for the API's types. schema.d.ts is generated from web/openapi.json: run `npm run types`.
import type { components } from './schema'

type Schemas = components['schemas']

export type Run = Schemas['RunOut']
export type RunSummary = Schemas['RunSummary']
export type RunStatus = Run['status']
export type RunEvent = Schemas['RunEvent']
export type Stage = NonNullable<RunEvent['stage']>
export type Role = NonNullable<RunEvent['role']>
export type Source = Schemas['SourceOut']
export type Claim = Schemas['Claim']
export type Review = Schemas['Review']
export type ClaimCheck = Schemas['ClaimCheck']
export type Session = Schemas['SessionOut']
export type Health = Schemas['Health']
export type ErrorBody = Schemas['ErrorBody']

export const FINISHED: ReadonlySet<RunStatus> = new Set<RunStatus>([
  'approved',
  'approved_after_revision',
  'not_approved',
  'failed',
  'interrupted',
])

export const isFinished = (status: RunStatus): boolean => FINISHED.has(status)
