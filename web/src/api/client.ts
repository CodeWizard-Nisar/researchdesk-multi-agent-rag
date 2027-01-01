// Calls to the ResearchDesk web API. In development Vite proxies /api to it (vite.config.ts);
// set VITE_API_URL to call an API somewhere else (its CORS_ORIGINS must then allow this app).
import type { ErrorBody, Health, Run, RunSummary } from './types'

export const API_URL: string = (import.meta.env.VITE_API_URL ?? '').replace(/\/+$/, '')

const TOKEN_KEY = 'researchdesk.token'

// Only needed when the API sets API_TOKEN. Kept in this browser's storage, never in the URL.
export function getToken(): string {
  return localStorage.getItem(TOKEN_KEY) ?? ''
}

export function setToken(token: string): void {
  if (token) localStorage.setItem(TOKEN_KEY, token)
  else localStorage.removeItem(TOKEN_KEY)
}

export class ApiError extends Error {
  readonly status: number
  readonly code: string

  constructor(status: number, code: string, message: string) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
  }
}

export function authHeaders(): Record<string, string> {
  const token = getToken()
  return token ? { Authorization: `Bearer ${token}` } : {}
}

// The API's errors are {code, message}; a 422 from FastAPI is {detail: [...]}.
export async function errorFrom(response: Response): Promise<ApiError> {
  let body: unknown
  try {
    body = await response.json()
  } catch {
    body = undefined
  }
  if (body && typeof body === 'object' && 'code' in body && 'message' in body) {
    const { code, message } = body as ErrorBody
    return new ApiError(response.status, code, message)
  }
  if (response.status === 422) {
    return new ApiError(422, 'invalid_request', 'The question must be between 3 and 2,000 characters.')
  }
  return new ApiError(response.status, 'error', `The API answered ${response.status} ${response.statusText}.`)
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  let response: Response
  try {
    response = await fetch(`${API_URL}${path}`, {
      ...init,
      headers: { Accept: 'application/json', ...authHeaders(), ...init.headers },
    })
  } catch {
    throw new ApiError(0, 'unreachable', 'The API is not reachable. Is `uv run researchdesk-api` running?')
  }
  if (!response.ok) throw await errorFrom(response)
  return (await response.json()) as T
}

export const api = {
  health: (signal?: AbortSignal) => request<Health>('/api/health', { signal }),
  runs: (limit = 50, signal?: AbortSignal) => request<RunSummary[]>(`/api/runs?limit=${limit}`, { signal }),
  run: (id: string, signal?: AbortSignal) => request<Run>(`/api/runs/${encodeURIComponent(id)}`, { signal }),
  ask: (question: string) =>
    request<Run>('/api/runs', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ question }),
    }),
}
