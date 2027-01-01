/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** The web API's address, when it is not behind the dev server's /api proxy. */
  readonly VITE_API_URL?: string
}
