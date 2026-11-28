/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** Base URL of the UI API, e.g. http://localhost:8000 (no trailing slash). Set at BUILD time. */
  readonly VITE_API_BASE_URL?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}
