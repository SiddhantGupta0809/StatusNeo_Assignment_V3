import type { ContextBlock, RetrievedChunk } from '@/types';

/** The chunk ids that reached the language model (the context blocks), for the "Sent to the model" tag. */
export const sentToModelIds = (context: ContextBlock[] | undefined): Set<number> =>
  new Set((context ?? []).map((b) => b.chunkId).filter((id): id is number => id !== null));

/** "p.14", "p.14-15" or "p.?" */
export const formatPages = (c: Pick<RetrievedChunk, 'page' | 'pageEnd'>): string =>
  c.page === null ? 'p.?' : c.pageEnd === null || c.pageEnd === c.page ? `p.${c.page}` : `p.${c.page}-${c.pageEnd}`;

/** A short one-line preview of a chunk (whitespace collapsed). */
export const snippet = (text: string, max = 160): string => {
  const flat = text.replace(/\s+/g, ' ').trim();
  return flat.length > max ? `${flat.slice(0, max).trimEnd()}…` : flat;
};
