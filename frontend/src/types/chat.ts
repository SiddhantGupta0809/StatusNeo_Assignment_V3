import type { SourceRef } from './testCase';

export interface ChatMessage {
  id: string;
  role: 'user' | 'assistant';
  content: string;
  /** RAG bots only. */
  citations?: SourceRef[];
  latencyMs?: number;
}

export interface ChatReply {
  content: string;
  citations?: SourceRef[];
  latencyMs: number;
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
