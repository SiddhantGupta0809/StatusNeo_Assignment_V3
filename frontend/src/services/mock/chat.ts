/** MOCK ONLY. A canned classifier prediction. (RAG and conversational chat call their real endpoints.) */
import type { ClassifierInput, ClassifierPrediction } from '@/types';
import { CLASSIFIER_LABELS } from './bots';

const CLASSIFY_RULES: [string, string[]][] = [
  ['Invoice', ['invoice', 'amount due', 'gstin', 'bill to', 'total']],
  ['Resume', ['experience', 'education', 'curriculum', 'skills', 'resume']],
  ['Contract', ['agreement', 'party', 'governing law', 'term:', 'confidential']],
  ['Policy', ['policy', 'purpose', 'scope', 'employees must', 'compliance']],
];

export function mockClassify(input: ClassifierInput): ClassifierPrediction {
  const text = `${input.text ?? ''} ${input.fileName ?? ''}`.toLowerCase();
  const scores = CLASSIFY_RULES.map(([label, words]) => ({ label, hits: words.filter((w) => text.includes(w)).length }));
  scores.sort((a, b) => b.hits - a.hits);
  const top = scores[0].hits > 0 ? scores[0].label : CLASSIFIER_LABELS[3];
  const confidence = scores[0].hits > 0 ? Math.min(0.99, 0.72 + scores[0].hits * 0.08) : 0.41;
  const others = CLASSIFIER_LABELS.filter((l) => l !== top);
  const rest = 1 - confidence;
  const r = (n: number) => Math.round(n * 1000) / 1000;
  return {
    label: top, confidence: r(confidence),
    top3: [{ label: top, score: r(confidence) }, { label: others[0], score: r(rest * 0.65) }, { label: others[1], score: r(rest * 0.35) }],
    latencyMs: 120 + Math.round(Math.random() * 240),
  };
}
