/** MOCK ONLY. Canned playground responses so every bot type feels alive. */
import type { Bot, ChatReply, ClassifierInput, ClassifierPrediction, ChatMessage } from '@/types';
import { CLASSIFIER_LABELS } from './bots';

const HB = 'Company_Policy_Handbook_v1.0.pdf';
const SEC = 'IT_Security_Standard_v2.pdf';

interface Canned { keywords: string[]; answer: string; citations: { document: string; page: number }[] }

const RAG_KB: Canned[] = [
  { keywords: ['sick'], answer: 'A confirmed full-time employee gets 10 days of Sick Leave per leave year. A medical certificate is needed if you are absent for more than 2 consecutive working days.', citations: [{ document: HB, page: 14 }] },
  { keywords: ['notice', 'resign'], answer: 'The notice period is 30 calendar days during probation, 60 calendar days for confirmed employees below Manager level, and 90 calendar days at Manager level and above.', citations: [{ document: HB, page: 31 }] },
  { keywords: ['password'], answer: 'Passwords must have at least 12 characters and be changed every 90 calendar days. Multi-factor authentication is mandatory on email, VPN and cloud systems.', citations: [{ document: SEC, page: 4 }, { document: HB, page: 27 }] },
  { keywords: ['office', 'hybrid', 'remote'], answer: 'You must work from the office at least 3 working days per week, including Tuesday and Wednesday.', citations: [{ document: HB, page: 20 }] },
  { keywords: ['claim', 'reimburse', 'expense'], answer: 'Expense claims must be submitted within 30 calendar days of the expense date, and Finance pays approved claims within 7 calendar days.', citations: [{ document: HB, page: 17 }] },
  { keywords: ['probation'], answer: 'Probation lasts 90 calendar days and HR can extend it once by up to 30 calendar days.', citations: [{ document: HB, page: 7 }] },
  { keywords: ['leave', 'vacation', 'holiday'], answer: 'Confirmed employees get 8 days of Casual Leave, 10 days of Sick Leave and 18 days of Earned Leave per leave year, plus 12 company holidays.', citations: [{ document: HB, page: 14 }] },
];

const CONV_REPLIES: Canned[] = [
  { keywords: ['hello', 'hi', 'hey'], answer: 'Hello! I am HRHelper. I can help with leave, expense claims and benefits. What would you like to know?', citations: [] },
  { keywords: ['leave', 'vacation'], answer: 'For Earned Leave of more than 3 working days, please apply at least 10 working days ahead. Do you want me to walk you through the steps?', citations: [] },
  { keywords: ['salary', 'pay'], answer: 'I cannot share individual salary details. I can explain how pay reviews and salary bands work in general.', citations: [] },
  { keywords: ['thanks', 'thank'], answer: 'You are welcome! Let me know if there is anything else I can help with.', citations: [] },
];

const pick = (table: Canned[], text: string): Canned | undefined => {
  const t = text.toLowerCase();
  return table.find((c) => c.keywords.some((k) => t.includes(k)));
};

export function mockLatency(): number {
  return 700 + Math.round(Math.random() * 1400);
}

export function mockChatReply(bot: Bot, message: string, _history: ChatMessage[]): ChatReply {
  const latencyMs = mockLatency();
  if (bot.type === 'rag') {
    const hit = pick(RAG_KB, message);
    if (hit) return { content: hit.answer, citations: hit.citations, latencyMs };
    return { content: 'I could not find this in the knowledge base. Please rephrase the question or contact the HR Helpdesk at hr.helpdesk@nexora.example.', citations: [], latencyMs };
  }
  const hit = pick(CONV_REPLIES, message);
  return { content: hit?.answer ?? 'I can help with leave, claims, benefits and policies. Could you tell me a bit more about what you need?', latencyMs };
}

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
