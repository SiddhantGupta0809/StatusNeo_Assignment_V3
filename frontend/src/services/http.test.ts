import { afterEach, describe, expect, it, vi } from 'vitest';
import { ApiError, apiGet } from './http';

const respond = (body: unknown, init: { status?: number } = {}) =>
  vi.fn().mockResolvedValue({ ok: (init.status ?? 200) < 400, status: init.status ?? 200, json: async () => body });

afterEach(() => { vi.unstubAllEnvs(); vi.unstubAllGlobals(); });

describe('apiGet', () => {
  it('calls the configured base URL (trailing slash trimmed) with query params, skipping empty ones', async () => {
    vi.stubEnv('VITE_API_BASE_URL', 'http://api.test/');
    const fetchMock = respond([{ ok: true }]);
    vi.stubGlobal('fetch', fetchMock);
    await expect(apiGet('/api/v1/bots', { type: 'rag', other: undefined })).resolves.toEqual([{ ok: true }]);
    expect(fetchMock.mock.calls[0][0]).toBe('http://api.test/api/v1/bots?type=rag');
  });

  it('explains a missing VITE_API_BASE_URL', async () => {
    vi.stubEnv('VITE_API_BASE_URL', '');
    await expect(apiGet('/x')).rejects.toThrow(/VITE_API_BASE_URL/);
  });

  it('surfaces the API detail message on errors', async () => {
    vi.stubEnv('VITE_API_BASE_URL', 'http://api.test');
    vi.stubGlobal('fetch', respond({ detail: 'Bot not found' }, { status: 404 }));
    const err = (await apiGet('/x').catch((e: unknown) => e)) as ApiError;
    expect(err).toBeInstanceOf(ApiError);
    expect(err.message).toBe('Bot not found');
    expect(err.status).toBe(404);
  });

  it('turns a network failure into a helpful message', async () => {
    vi.stubEnv('VITE_API_BASE_URL', 'http://api.test');
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('Failed to fetch')));
    await expect(apiGet('/x')).rejects.toThrow(/Cannot reach the API.*ALLOWED_ORIGINS/);
  });
});
