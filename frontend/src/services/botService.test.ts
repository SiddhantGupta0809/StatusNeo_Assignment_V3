import { afterEach, describe, expect, it, vi } from 'vitest';
import { getBot, getBotTypes, getBots } from './botService';

const stubFetch = (body: unknown, status = 200) => {
  const fn = vi.fn().mockResolvedValue({ ok: status < 400, status, json: async () => body });
  vi.stubGlobal('fetch', fn);
  vi.stubEnv('VITE_API_BASE_URL', 'http://api.test');
  return fn;
};
afterEach(() => { vi.unstubAllEnvs(); vi.unstubAllGlobals(); vi.restoreAllMocks(); });

const bot = (id: string, type: string, endpointUrl: string | null = 'https://placeholder.invalid/x') =>
  ({ id, name: `Bot ${id}`, type, description: 'd', endpointUrl });

describe('botService (API)', () => {
  it('getBotTypes keeps name/code and ignores unknown codes with a warning', async () => {
    stubFetch([
      { id: '1', code: 'rag', name: 'RAG', description: null },
      { id: '9', code: 'hologram', name: 'Hologram', description: null },
    ]);
    const warn = vi.spyOn(console, 'warn').mockImplementation(() => undefined);
    const types = await getBotTypes();
    expect(types.map((t) => t.code)).toEqual(['rag']);
    expect(types[0].name).toBe('RAG');
    expect(warn).toHaveBeenCalledWith(expect.stringContaining('hologram'));
  });

  it('getBots passes the type filter and preserves a null endpointUrl', async () => {
    const fetchMock = stubFetch([bot('1', 'rag'), bot('4', 'conversational', null)]);
    const bots = await getBots('rag');
    expect(String(fetchMock.mock.calls[0][0])).toBe('http://api.test/api/v1/bots?type=rag');
    expect(bots[1].endpointUrl).toBeNull();
  });

  it('getBots without a type sends no filter', async () => {
    const fetchMock = stubFetch([]);
    await getBots();
    expect(String(fetchMock.mock.calls[0][0])).toBe('http://api.test/api/v1/bots');
  });

  it('getBot calls /bots/{id} and reports 404 clearly', async () => {
    const fetchMock = stubFetch({ detail: 'Bot not found' }, 404);
    await expect(getBot('99')).rejects.toThrow('Bot not found');
    expect(String(fetchMock.mock.calls[0][0])).toBe('http://api.test/api/v1/bots/99');
  });
});
