import { afterEach, describe, expect, it, vi } from 'vitest';
import type { Bot, ChatMessage } from '@/types';
import { callChatEndpoint } from './botChatService';
import { sendMessage } from './chatService';

const bot = (over: Partial<Bot> = {}): Bot => ({ id: '9', name: 'HDFC_Bank_Conversational_bot', type: 'conversational', description: 'd', endpointUrl: 'https://engine.test/chat/hdfc_bank_policies/messages', ...over });
const reply = (body: unknown, status = 200) => vi.fn().mockResolvedValue({ ok: status < 400, status, json: async () => body });
let fetchMock: ReturnType<typeof vi.fn>;
const use = (body: unknown, status = 200) => { fetchMock = reply(body, status); vi.stubGlobal('fetch', fetchMock); };
const sent = () => JSON.parse((fetchMock.mock.calls[0][1] as RequestInit).body as string);
const msg = (i: number): ChatMessage => ({ id: String(i), role: i % 2 ? 'assistant' : 'user', content: `m${i}`, latencyMs: 5, citations: [{ document: 'D', page: 1 }] });

afterEach(() => { vi.unstubAllGlobals(); vi.useRealTimers(); });

describe('callChatEndpoint', () => {
  it('POSTs the message and the history (role and content only) to the bot endpoint', async () => {
    use({ content: 'Hi!', citations: [], latencyMs: 12 });
    const out = await callChatEndpoint(bot(), 'hello', [msg(0), msg(1)]);
    expect(fetchMock.mock.calls[0][0]).toBe('https://engine.test/chat/hdfc_bank_policies/messages');
    expect((fetchMock.mock.calls[0][1] as RequestInit).method).toBe('POST');
    expect(sent()).toEqual({ message: 'hello', history: [{ role: 'user', content: 'm0' }, { role: 'assistant', content: 'm1' }] });
    expect(out).toEqual({ content: 'Hi!', citations: [], latencyMs: 12 });
  });

  it('sends at most the last 20 messages', async () => {
    use({ content: 'ok' });
    await callChatEndpoint(bot(), 'q', Array.from({ length: 30 }, (_, i) => msg(i)));
    const history = sent().history as { content: string }[];
    expect(history).toHaveLength(20);
    expect(history[0].content).toBe('m10');
    expect(history[19].content).toBe('m29');
  });

  it('maps citations: link, official / third-party label, and a missing page becomes 0', async () => {
    use({ content: 'x [1]', citations: [
      { document: 'Grievance Redressal', url: 'https://www.hdfc.bank.in/g', sourceType: 'official' },
      { document: 'News', url: 'https://news.example/a', sourceType: 'third_party', page: 4 },
      { document: 'Odd', page: null, sourceType: 'banana' },
    ] });
    const out = await callChatEndpoint(bot(), 'q');
    expect(out.citations).toEqual([
      { document: 'Grievance Redressal', page: 0, url: 'https://www.hdfc.bank.in/g', sourceType: 'official' },
      { document: 'News', page: 4, url: 'https://news.example/a', sourceType: 'third_party' },
      { document: 'Odd', page: 0, url: null },
    ]);
  });

  it('measures the latency itself when the bot does not report it', async () => {
    use({ content: 'ok' });
    expect((await callChatEndpoint(bot(), 'q')).latencyMs).toBeGreaterThanOrEqual(0);
  });

  it('explains a bot with no endpoint URL, without calling the network', async () => {
    use({});
    await expect(callChatEndpoint(bot({ endpointUrl: null }), 'q')).rejects.toThrow(/no endpoint URL/);
    await expect(callChatEndpoint(bot({ endpointUrl: '  ' }), 'q')).rejects.toThrow(/no endpoint URL/);
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it('turns a network or CORS failure into a helpful message naming the bot address', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('Failed to fetch')));
    await expect(callChatEndpoint(bot(), 'q')).rejects.toThrow(/Cannot reach the bot at https:\/\/engine\.test.*ALLOWED_ORIGINS/);
  });

  it('shows the API detail for HTTP errors and a generic message otherwise', async () => {
    use({ detail: 'The language model service is unavailable.' }, 502);
    await expect(callChatEndpoint(bot(), 'q')).rejects.toThrow('The language model service is unavailable.');
    use({ oops: true }, 500);
    await expect(callChatEndpoint(bot(), 'q')).rejects.toThrow(/HTTP 500/);
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok: true, status: 200, json: async () => { throw new Error('bad json'); } }));
    await expect(callChatEndpoint(bot(), 'q')).rejects.toThrow(/unreadable response/);
    use({ citations: [] });
    await expect(callChatEndpoint(bot(), 'q')).rejects.toThrow(/without any text/);
  });

  it('gives up after 60 seconds', async () => {
    vi.useFakeTimers();
    vi.stubGlobal('fetch', vi.fn((_url: string, init: RequestInit) => new Promise((_res, rej) => {
      init.signal?.addEventListener('abort', () => rej(new DOMException('aborted', 'AbortError')));
    })));
    const pending = expect(callChatEndpoint(bot(), 'q')).rejects.toThrow(/did not answer within 60 seconds/);
    await vi.advanceTimersByTimeAsync(60_000);
    await pending;
  });
});

describe('sendMessage', () => {
  it('uses the real endpoint for conversational bots', async () => {
    use({ content: 'real answer', latencyMs: 3 });
    await expect(sendMessage(bot(), 'hi', [])).resolves.toMatchObject({ content: 'real answer' });
    expect(fetchMock).toHaveBeenCalledOnce();
  });

  it('still answers RAG bots from the canned replies and never calls the network', async () => {
    vi.useFakeTimers();
    use({ content: 'should not be used' });
    const pending = sendMessage(bot({ type: 'rag', endpointUrl: 'https://x.test/ask' }), 'How many days of sick leave do I get?', []);
    await vi.runAllTimersAsync();
    const out = await pending;
    expect(out.content).not.toBe('should not be used');
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it('refuses to chat with a classifier', async () => {
    await expect(sendMessage(bot({ type: 'classifier' }), 'x')).rejects.toThrow(/Classifier bots do not support chat/);
  });
});
