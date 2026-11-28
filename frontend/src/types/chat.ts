import type { SourceRef } from './testCase';

/** A chunk the RAG bot retrieved, in rank order (rank 1 first). */
export interface RetrievedChunk {
  chunkId: number;
  page: number | null;
  pageEnd: number | null;
  similarity: number;
  sectionPath: string | null;
  text: string;
}

/** A block of context exactly as the RAG bot sent it to its language model. */
export interface ContextBlock {
  n: number;
  chunkId: number | null;
  document: string;
  page: number | null;
  section?: string | null;
  text: string;
}

export interface ChatMessage {
  id: string;
  role: 'user' | 'assistant';
  content: string;
  /** RAG bots only. */
  citations?: SourceRef[];
  latencyMs?: number;
  /** RAG bots: true when the bot declined to answer. */
  refused?: boolean;
  /** RAG bots: the chunks that were retrieved, and the context blocks that reached the model. */
  retrieved?: RetrievedChunk[];
  context?: ContextBlock[];
}

export interface ChatReply {
  content: string;
  citations?: SourceRef[];
  latencyMs: number;
  refused?: boolean;
  retrieved?: RetrievedChunk[];
  context?: ContextBlock[];
}

export interface ClassifierInput {
  text?: string;
  fileName?: string;
}

export interface ClassifierPrediction {
  label: string;
  confidence: number;
  top3: { label: string; score: number }[];
  latencyMs: number;
}
