/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** Base URL of the Projects Service API (default `/api`, proxied by Vite in dev and nginx in prod). */
  readonly VITE_API_BASE?: string
}

interface ImportMeta {
  readonly env: ImportMetaEnv
}
