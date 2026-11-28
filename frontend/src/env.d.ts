/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** Base URL of the UI API, e.g. http://localhost:8000 (no trailing slash). Set at BUILD time. */
  readonly VITE_API_BASE_URL?: string;
  /** Base URL of the Engine, e.g. http://localhost:8001 (no trailing slash). Used to start runs and generate test cases. */
  readonly VITE_ENGINE_BASE_URL?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}
