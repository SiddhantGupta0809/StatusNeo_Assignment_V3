import type { BotType } from '@/types';

export interface BotTypeMeta {
  label: string;
  short: string;
  description: string;
}

/** Display metadata per bot type. Single source of truth for labels in the UI. */
export const BOT_TYPE_META: Record<BotType, BotTypeMeta> = {
  rag: { label: 'RAG Chatbot', short: 'RAG', description: 'Answers questions from a document knowledge base.' },
  conversational: { label: 'Conversational Chatbot', short: 'Conversational', description: 'General multi-turn assistant.' },
  classifier: { label: 'Document Classifier', short: 'Classifier', description: 'Classifies documents into labels.' },
};
