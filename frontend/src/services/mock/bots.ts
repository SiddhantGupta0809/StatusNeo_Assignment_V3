import type { Bot } from '@/types';

const BASE = 'https://api.mock.nexora.example/v1';

export const MOCK_BOTS: Bot[] = [
  { id: 'bot-rag-1', name: 'PolicyBot', type: 'rag', description: 'Answers HR and IT policy questions from the company handbook.', endpointUrl: `${BASE}/rag/policybot/ask` },
  { id: 'bot-rag-2', name: 'SupportDocsBot', type: 'rag', description: 'Answers product-support questions from the support knowledge base.', endpointUrl: `${BASE}/rag/supportdocs/ask` },
  { id: 'bot-conv-1', name: 'HRHelper', type: 'conversational', description: 'Multi-turn HR assistant for leave, claims and benefits.', endpointUrl: `${BASE}/chat/hrhelper/messages` },
  { id: 'bot-conv-2', name: 'OnboardingCoach', type: 'conversational', description: 'Guides new joiners through their first 90 days.', endpointUrl: `${BASE}/chat/onboardingcoach/messages` },
  { id: 'bot-clf-1', name: 'DocTypeClassifier', type: 'classifier', description: 'Classifies incoming documents as Invoice, Resume, Contract or Policy.', endpointUrl: `${BASE}/classify/doctype/predict` },
  { id: 'bot-clf-2', name: 'LegacySorter', type: 'classifier', description: 'Older rule-assisted document sorter kept for comparison.', endpointUrl: `${BASE}/classify/legacysorter/predict` },
];

export { CLASSIFIER_LABELS } from '@/config/classifierLabels';
