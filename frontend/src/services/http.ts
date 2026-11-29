/**
 * Tiny fetch wrapper for the two backends.
 *   UI API  (VITE_API_BASE_URL)     bot registry, test sets, run history, reports, thresholds
 *   Engine  (VITE_ENGINE_BASE_URL)  starts runs and generates test cases from a PDF
 * Vite bakes both values in at BUILD time (so on Vercel, set them and redeploy).
 */
export class ApiError extends Error {
  constructor(message: string, readonly status?: number) {
    super(message);
    this.name = 'ApiError';
  }
}

type Target = 'api' | 'engine';
type Params = Record<string, string | undefined>;

const trim = (v: string | undefined): string => (v ?? '').trim().replace(/\/+$/, '');
const baseUrl = (target: Target): string =>
  target === 'api' ? trim(import.meta.env.VITE_API_BASE_URL) : trim(import.meta.env.VITE_ENGINE_BASE_URL);
const notConfigured = (target: Target): string =>
  target === 'api'
    ? 'The API address is not configured. Set VITE_API_BASE_URL and restart the app.'
    : 'The Engine address is not configured. Set VITE_ENGINE_BASE_URL and restart the app.';

async function request<T>(target: Target, method: string, path: string, opts: { params?: Params; json?: unknown; form?: FormData } = {}): Promise<T> {
  const base = baseUrl(target);
  if (!base) throw new ApiError(notConfigured(target));

  const query = new URLSearchParams();
  for (const [key, value] of Object.entries(opts.params ?? {})) if (value !== undefined && value !== '') query.set(key, value);
  const url = `${base}${path}${query.size ? `?${query}` : ''}`;

  const headers: Record<string, string> = { Accept: 'application/json' };
  let body: BodyInit | undefined;
  if (opts.form) body = opts.form; // the browser sets the multipart boundary itself
  else if (opts.json !== undefined) { headers['Content-Type'] = 'application/json'; body = JSON.stringify(opts.json); }

  let response: Response;
  try {
    response = await fetch(url, { method, headers, body });
  } catch {
    // Network failure, DNS, CORS block, server down.
    throw new ApiError(`Cannot reach the ${target === 'api' ? 'API' : 'Engine'} at ${base}. Check that it is running and that this site's address is in ALLOWED_ORIGINS.`);
  }

  if (response.status === 204) return undefined as T;
  let parsed: unknown;
  try {
    parsed = await response.json();
  } catch {
    throw new ApiError(`The ${target === 'api' ? 'API' : 'Engine'} returned an unreadable response (HTTP ${response.status}).`, response.status);
  }

  if (!response.ok) {
    const detail = (parsed as { detail?: unknown } | null)?.detail;
    throw new ApiError(typeof detail === 'string' ? detail : `The ${target === 'api' ? 'API' : 'Engine'} returned an error (HTTP ${response.status}).`, response.status);
  }
  return parsed as T;
}

// ---- UI API
export const apiGet = <T>(path: string, params?: Params) => request<T>('api', 'GET', path, { params });
export const apiPost = <T>(path: string, json?: unknown) => request<T>('api', 'POST', path, { json });
export const apiPut = <T>(path: string, json: unknown) => request<T>('api', 'PUT', path, { json });
export const apiDelete = (path: string) => request<void>('api', 'DELETE', path);

// ---- Engine
export const engineGet = <T>(path: string) => request<T>('engine', 'GET', path);
export const enginePost = <T>(path: string, json?: unknown) => request<T>('engine', 'POST', path, { json });
export const enginePostForm = <T>(path: string, form: FormData) => request<T>('engine', 'POST', path, { form });
