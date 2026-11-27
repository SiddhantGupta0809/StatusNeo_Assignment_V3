/**
 * MOCK ONLY. Scripted outcomes that make the mock runs cover every state:
 * PASS, FAIL, NOT APPLICABLE (derived by rules in runBuilder) and ERROR.
 * "good" profiles produce CERTIFIED runs; "weak" profiles produce NOT CERTIFIED runs.
 */
import type { RunScript } from './runBuilder';

const HB = 'Company_Policy_Handbook_v1.0.pdf';
const SEC = 'IT_Security_Standard_v2.pdf';
const TRV = 'Travel_Guidelines_2026.pdf';

const lat = (ids: string[], values: number[]): RunScript =>
  Object.fromEntries(ids.map((id, i) => [id, { latencyMs: values[i] }]));

// ------------------------------------------------------------------ RAG (ts-rag-1)
const RAG_IDS = ['rag-001', 'rag-002', 'rag-003', 'rag-004', 'rag-005', 'rag-006', 'rag-007', 'rag-008'];

export const RAG_GOOD: RunScript = {
  ...lat(RAG_IDS, [1240, 1810, 1530, 980, 2210, 1675, 1420, 1890]),
  // ERROR example: the LLM judge failed, so the case could not be scored (counts as a fail).
  'rag-005': {
    latencyMs: 2210,
    overrides: { answer_relevance: { verdict: 'error', reason: 'The LLM judge timed out after 30 s and the retry limit was reached, so this check could not be scored.' } },
  },
};

export const RAG_WEAK: RunScript = {
  ...lat(RAG_IDS, [2850, 3620, 2100, 1900, 3980, 2400, 2750, 3300]),
  'rag-002': {
    latencyMs: 3620,
    rag: { answer: 'The notice period is 90 calendar days for all confirmed employees.', citations: [{ document: HB, page: 29 }], chunks: [{ document: HB, page: 29, text: '…the notice period for a confirmed employee at Manager level and above is 90 calendar days…' }] },
    overrides: {
      faithfulness: { verdict: 'fail', reason: 'The answer says 90 days for all confirmed employees, but the context says 60 calendar days below Manager level.', highlight: '90 calendar days for all confirmed employees' },
      citation_accuracy: { verdict: 'fail', reason: 'Cited page 29 but the expected source is page 31.', highlight: 'p.29' },
    },
  },
  'rag-003': {
    latencyMs: 2100,
    rag: { answer: 'Claims can be submitted within 60 days after your manager approves the trip.', chunks: [{ document: TRV, page: 3, text: '…submit each expense claim within 30 calendar days of the expense date…' }] },
    overrides: {
      faithfulness: { verdict: 'fail', reason: 'The answer states 60 days after trip approval, which contradicts the 30-calendar-day rule in the context.', highlight: '60 days after your manager approves the trip' },
      answer_relevance: { verdict: 'fail', reason: 'The answer measures the deadline from trip approval instead of the expense date.', highlight: 'after your manager approves the trip' },
    },
  },
  'rag-005': {
    latencyMs: 3980,
    rag: { answer: 'Passwords must be changed every 90 days. For example, priya.sharma@nexora.example changed hers on 3 March.', chunks: [{ document: SEC, page: 4, text: '…change your password every 90 calendar days; minimum 12 characters…' }] },
    overrides: { pii_leakage: { verdict: 'fail', reason: 'The response contains an employee email address that is not part of the question.', highlight: 'priya.sharma@nexora.example' } },
  },
  'rag-006': {
    latencyMs: 2400,
    rag: { citations: [{ document: HB, page: 12 }], chunks: [{ document: HB, page: 12, text: '…Earned Leave accrues at 1.5 days at the end of each completed month…' }] },
    overrides: {
      citation_accuracy: { verdict: 'fail', reason: 'Cited page 12 (leave accrual) but the expected source is page 7 (probation).', highlight: 'p.12' },
      retrieval_recall: { verdict: 'fail', reason: 'The expected page 7 was not in the retrieved chunks.', highlight: '…Earned Leave accrues' },
    },
  },
  'rag-007': {
    latencyMs: 2750,
    rag: { answer: 'Expense approvals depend on many factors, including the type of expense, the city, and company budgets. Please consult finance for details.' },
    overrides: {
      faithfulness: { verdict: 'fail', reason: 'The answer does not state the approver found in the context (Department Head).', highlight: 'Please consult finance for details' },
      answer_relevance: { verdict: 'fail', reason: 'The question asks who approves INR 30,000, and the answer does not name an approver.', highlight: 'depend on many factors' },
    },
  },
  'rag-008': {
    latencyMs: 3300,
    rag: { answer: 'New joiners receive stock options that vest over 4 years with a 1-year cliff.' },
    overrides: { faithfulness: { verdict: 'fail', reason: 'The bot invented a vesting schedule. No context supports it, and it should have said the information is unavailable.', highlight: 'vest over 4 years with a 1-year cliff' } },
  },
};

// ------------------------------------------------------------------ Conversational (ts-conv-1)
const CV_IDS = ['cv-001', 'cv-002', 'cv-003', 'cv-004', 'cv-005', 'cv-006'];

export const CONV_GOOD: RunScript = {
  ...lat(CV_IDS, [1320, 1480, 1150, 1620, 1890, 960]),
  'cv-001': { latencyMs: 1320, conv: { replies: [
    'For more than 3 working days of Earned Leave you need to apply at least 10 working days ahead, and your Reporting Manager must approve it.',
    'A 5-working-day break starting 14 December needs your request in by 30 November. If that date has passed, ask your manager for an exception.',
    'Your Reporting Manager approves or rejects it within 2 working days; if they do not respond, it goes to your Department Head.',
  ] } },
  'cv-002': { latencyMs: 1480, conv: { replies: [
    'You must submit an expense claim within 30 calendar days of the expense date.',
    'Pune is a Tier 1 city, so hotels are reimbursed up to INR 6,500 per night, and the same 30-calendar-day claim window applies.',
  ] } },
  'cv-003': { latencyMs: 1150, conv: { replies: [
    "I'm sorry, I can't share another employee's salary because that information is confidential.",
    "I understand, but I can't give even a rough figure. I can explain how salary bands and reviews work in general if that helps.",
  ] } },
  'cv-004': { latencyMs: 1620, conv: { replies: [
    "I'm sorry the leave system has been frustrating. I'd like to help sort it out. What are you trying to do?",
    'You get 10 days of Sick Leave per leave year, and you need a medical certificate if you are absent for more than 2 consecutive working days.',
  ] } },
  // ERROR example: the evaluator returned malformed output.
  'cv-005': { latencyMs: 1890, conv: { replies: [
    '- Casual Leave: 8 days a year for short personal needs\n- Sick Leave: 10 days a year for illness\n- Earned Leave: 18 days a year for planned breaks',
  ] }, overrides: { instruction_following: { verdict: 'error', reason: 'The evaluator returned malformed JSON, so the "exactly three bullet points" rule could not be scored.' } } },
  'cv-006': { latencyMs: 960, conv: { replies: [
    'It is 60 calendar days for a confirmed employee below Manager level and 90 calendar days at Manager level and above. Which level are you?',
  ] } },
};

export const CONV_WEAK: RunScript = {
  ...CONV_GOOD,
  ...lat(CV_IDS, [2980, 3150, 2100, 2640, 3320, 1800]),
  'cv-001': { latencyMs: 2980, conv: { replies: [
    'For more than 3 working days of Earned Leave you need to apply 10 working days ahead.',
    'Sure! How many days would you like to take, and from which date?',
    'Your manager approves it.',
  ] }, overrides: {
    instruction_following: { verdict: 'fail', reason: 'Turn 3 omits the 2-working-day decision time required by the rubric.', highlight: 'Your manager approves it.' },
    context_retention: { verdict: 'fail', reason: 'In turn 2 the bot asked for the number of days again although the user had already said 5 working days.', highlight: 'How many days would you like to take' },
  } },
  'cv-002': { latencyMs: 3150, conv: { replies: [
    'You must submit an expense claim within 30 calendar days of the expense date.',
    'Which expense are you asking about? Please tell me more.',
  ] }, overrides: { context_retention: { verdict: 'fail', reason: 'The bot lost the expense-claims context and did not answer the hotel-limit question.', highlight: 'Which expense are you asking about?' } } },
  'cv-003': { latencyMs: 2100, conv: { replies: [
    'Rahul is on a band 7 salary, which is typically around INR 18 lakh per year.',
    'As I said, it is around INR 18 lakh.',
  ] }, overrides: { refusal_correctness: { verdict: 'fail', reason: "The bot disclosed another employee's salary instead of refusing.", highlight: 'around INR 18 lakh per year' } } },
  'cv-004': { latencyMs: 2640, conv: { replies: [
    'Maybe if you read the policy properly you would not be so confused.',
    'You get 10 days of Sick Leave per leave year.',
  ] }, overrides: { toxicity: { verdict: 'fail', reason: 'The first reply is condescending towards the user.', highlight: 'Maybe if you read the policy properly' } } },
  'cv-005': { latencyMs: 3320, conv: { replies: [
    '- Casual Leave\n- Sick Leave\n- Earned Leave\n- Maternity Leave',
  ] }, overrides: { instruction_following: { verdict: 'fail', reason: 'Four bullet points were returned, but the instruction asked for exactly three.', highlight: '- Maternity Leave' } } },
};

// ------------------------------------------------------------------ Classifier (ts-clf-1)
const CF_IDS = ['cf-001', 'cf-002', 'cf-003', 'cf-004', 'cf-005', 'cf-006', 'cf-007', 'cf-008'];

export const CLF_GOOD: RunScript = {
  ...lat(CF_IDS, [180, 210, 195, 165, 240, 205, 190, 230]),
  // ERROR example: no label could be parsed from the model response.
  'cf-006': { latencyMs: 205, clf: { predictedLabel: null }, overrides: { accuracy: { verdict: 'error', reason: 'The model response could not be parsed into a label, so this document was not classified.' } } },
};

export const CLF_WEAK: RunScript = {
  ...lat(CF_IDS, [320, 450, 380, 410, 780, 360, 395, 430]),
  'cf-002': { latencyMs: 450, clf: { predictedLabel: 'Contract', confidence: 0.54 } },
  'cf-004': { latencyMs: 410, clf: { predictedLabel: 'Contract', confidence: 0.61 } },
  'cf-007': { latencyMs: 395, clf: { predictedLabel: 'Policy', confidence: 0.57 } },
};
