/**
 * Tiny fetch wrapper for the UI API.
 * Base URL comes from VITE_API_BASE_URL, which Vite bakes in at BUILD time
 * (so on Vercel, set it and redeploy).
 */
export class ApiError extends Error {
  constructor(message: string, readonly status?: number) {
    super(message);
    this.name = 'ApiError';
  }
}

const baseUrl = (): string => (import.meta.env.VITE_API_BASE_URL ?? '').trim().replace(/\/+$/, '');

export async function apiGet<T>(path: string, params?: Record<string, string | undefined>): Promise<T> {
  const base = baseUrl();
  if (!base) throw new ApiError('The API address is not configured. Set VITE_API_BASE_URL and restart the app.');

  const query = new URLSearchParams();
  for (const [key, value] of Object.entries(params ?? {})) if (value !== undefined && value !== '') query.set(key, value);
  const url = `${base}${path}${query.size ? `?${query}` : ''}`;

  let response: Response;
  try {
    response = await fetch(url, { headers: { Accept: 'application/json' } });
  } catch {
    // Network failure, DNS, CORS block, server down.
    throw new ApiError(`Cannot reach the API at ${base}. Check that it is running and that this site's address is in ALLOWED_ORIGINS.`);
  }

  let body: unknown;
  try {
    body = await response.json();
  } catch {
    throw new ApiError(`The API returned an unreadable response (HTTP ${response.status}).`, response.status);
  }

  if (!response.ok) {
    const detail = (body as { detail?: unknown } | null)?.detail;
    throw new ApiError(typeof detail === 'string' ? detail : `The API returned an error (HTTP ${response.status}).`, response.status);
  }
  return body as T;
}
