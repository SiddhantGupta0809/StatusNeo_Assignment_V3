import type { Bot, ChatMessage, ChatReply, SourceRef } from '@/types';

const MAX_HISTORY = 20; // the bot accepts at most 20 earlier messages
const TIMEOUT_MS = 60_000;

interface ChatReplyDto {
  content?: unknown;
  citations?: { document?: unknown; page?: unknown; url?: unknown; sourceType?: unknown }[];
  latencyMs?: unknown;
}

const origin = (url: string): string => { try { return new URL(url).origin; } catch { return url; } };

function toCitations(raw: ChatReplyDto['citations']): SourceRef[] {
  return (raw ?? []).map((c) => ({
    document: String(c.document ?? 'Source'),
    page: typeof c.page === 'number' ? c.page : 0,
    url: typeof c.url === 'string' ? c.url : null,
    sourceType: c.sourceType === 'official' || c.sourceType === 'third_party' ? c.sourceType : undefined,
  }));
}

/**
 * POST {bot.endpointUrl} { message, history } -> ChatReply.
 * The bot is stateless: the last turns are sent with every message. Errors are turned into plain messages.
 */
export async function callChatEndpoint(bot: Bot, message: string, history: ChatMessage[] = []): Promise<ChatReply> {
  const url = bot.endpointUrl?.trim();
  if (!url) throw new Error(`${bot.name} has no endpoint URL yet. Set it in the bot registry first.`);

  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), TIMEOUT_MS);
  const started = performance.now();
  let response: Response;
  try {
    response = await fetch(url, {
      method: 'POST', signal: controller.signal,
      headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
      body: JSON.stringify({ message, history: history.slice(-MAX_HISTORY).map(({ role, content }) => ({ role, content })) }),
    });
  } catch (e) {
    if (e instanceof DOMException && e.name === 'AbortError') throw new Error(`${bot.name} did not answer within ${TIMEOUT_MS / 1000} seconds.`);
    throw new Error(`Cannot reach the bot at ${origin(url)}. Check that it is running and that this site's address is in ALLOWED_ORIGINS.`);
  } finally {
    clearTimeout(timer);
  }

  let body: unknown;
  try { body = await response.json(); } catch { throw new Error(`The bot returned an unreadable response (HTTP ${response.status}).`); }
  if (!response.ok) {
    const detail = (body as { detail?: unknown } | null)?.detail;
    throw new Error(typeof detail === 'string' ? detail : `The bot returned an error (HTTP ${response.status}).`);
  }

  const reply = body as ChatReplyDto;
  if (typeof reply.content !== 'string') throw new Error('The bot returned a reply without any text.');
  return {
    content: reply.content,
    citations: toCitations(reply.citations),
    latencyMs: typeof reply.latencyMs === 'number' ? reply.latencyMs : Math.round(performance.now() - started),
  };
}
