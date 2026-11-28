import type { Bot, ChatMessage, ChatReply, ContextBlock, RetrievedChunk, SourceRef } from '@/types';

const MAX_HISTORY = 20; // the bot accepts at most 20 earlier messages
const TIMEOUT_MS = 60_000;

interface ChatReplyDto {
  content?: unknown;
  citations?: { document?: unknown; page?: unknown; url?: unknown; sourceType?: unknown }[];
  latencyMs?: unknown;
  refused?: unknown;
  retrieved?: unknown;
  context?: unknown;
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

const num = (v: unknown): number | null => (typeof v === 'number' ? v : null);
const str = (v: unknown): string | null => (typeof v === 'string' ? v : null);

function toRetrieved(raw: unknown): RetrievedChunk[] | undefined {
  if (!Array.isArray(raw)) return undefined;
  return raw.map((r: Record<string, unknown>) => ({
    chunkId: num(r.chunkId) ?? 0, page: num(r.page), pageEnd: num(r.pageEnd), similarity: num(r.similarity) ?? 0,
    sectionPath: str(r.sectionPath), text: str(r.text) ?? '',
  }));
}

function toContext(raw: unknown): ContextBlock[] | undefined {
  if (!Array.isArray(raw)) return undefined;
  return raw.map((b: Record<string, unknown>, i) => ({
    n: num(b.n) ?? i + 1, chunkId: num(b.chunkId), document: str(b.document) ?? '', page: num(b.page), section: str(b.section), text: str(b.text) ?? '',
  }));
}

/**
 * POST {bot.endpointUrl} { message, history[, includeContext] } -> ChatReply.
 * `includeContext` (RAG bots) also asks for the retrieved chunks and the context the model saw.
 * The bot is stateless: the last turns are sent with every message. Errors are turned into plain messages.
 */
export async function callChatEndpoint(bot: Bot, message: string, history: ChatMessage[] = [], includeContext = false): Promise<ChatReply> {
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
      body: JSON.stringify({ message, history: history.slice(-MAX_HISTORY).map(({ role, content }) => ({ role, content })), ...(includeContext ? { includeContext: true } : {}) }),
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
    ...(typeof reply.refused === 'boolean' ? { refused: reply.refused } : {}),
    ...(includeContext ? { retrieved: toRetrieved(reply.retrieved), context: toContext(reply.context) } : {}),
  };
}
