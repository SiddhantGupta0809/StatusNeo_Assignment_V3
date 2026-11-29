type XLSXModule = typeof import('xlsx');
import type { ConversationalActual, ConversationalTestCase, Run } from '@/types';
import { buildMlWorkbook } from './excelMl';
import { formatScore, formatThreshold, formatLatency } from './format';
import { totalFailures } from './verdict';
import { BOT_TYPE_META } from '@/config/botTypes';

const VERDICT_TEXT = { pass: 'PASS', fail: 'FAIL', not_applicable: 'NOT APPLICABLE', error: 'ERROR (counted as FAIL)' } as const;

/** Excel allows at most 32,767 characters in one cell. */
export const CELL_LIMIT = 32000;
const clip = (text: string): string => (text.length > CELL_LIMIT ? `${text.slice(0, CELL_LIMIT)}\n[truncated: the full text is in the app]` : text);

const sources = (list: { document: string; page: number }[]): string => (list.length ? list.map((x) => `${x.document} p.${x.page}`).join('; ') : 'None (out of scope)');

const refusedText = (r: boolean | null) => (r === null ? 'unknown' : r ? 'Yes' : 'No');

/** A conversational case, turn by turn: one cell per column with "Turn n:" prefixes. */
function conversationCells(t: ConversationalTestCase, a: ConversationalActual) {
  const n = (i: number, text: string) => `Turn ${i + 1}: ${text}`;
  const turns = a.turns ?? [];
  return {
    input: [t.title, ...t.turns.map((x, i) => n(i, x.user))].join('\n'),
    expected: t.turns.map((x, i) => n(i, x.expectedBehaviour)).join('\n'),
    output: (a.error ? [`(conversation stopped) ${a.error}`] : []).concat(turns.length ? turns.map((x, i) => n(i, x.error ? `(failed) ${x.error}` : x.reply)) : a.replies.map((r, i) => n(i, r))).join('\n'),
    citations: turns.map((x, i) => n(i, x.citations === null ? 'not returned' : x.citations.length ? x.citations.map((c) => `${c.document}${c.sourceType ? ` [${c.sourceType}]` : ''}${c.url ? ` ${c.url}` : ''}`).join('; ') : 'None')).join('\n'),
    refused: turns.map((x, i) => n(i, refusedText(x.refused))).join('\n'),
    sourceText: t.expectedContext ? `Source text: ${t.expectedContext}` : '',
  };
}

/** One row per case with everything the case drawer shows: input, expected, actual, every check and the context. */
function buildCaseDetails(run: Run): (string | number)[][] {
  const header = ['Case ID', 'Origin', 'Input', 'Expected', 'Expected sources', 'Bot output', 'Citations', 'Refused', 'Latency (ms)',
    ...run.checks.flatMap((c) => [`${c.label}: verdict`, `${c.label}: reason`]), 'Context sent to the language model'];
  const rows = run.caseResults.map((cr) => {
    const t = cr.testCase;
    const a = cr.actual;
    const conv = t.botType === 'conversational' && a.botType === 'conversational' ? conversationCells(t, a) : undefined;
    const input = conv?.input ?? (t.botType === 'rag' ? t.question : t.botType === 'conversational' ? t.title : '');
    const expected = conv?.expected ?? (t.botType === 'rag' ? t.expectedAnswer : t.botType === 'conversational' ? t.turns.map((x) => x.expectedBehaviour).join('\n') : '');
    const expectedSources = t.botType === 'rag' ? sources(t.expectedSources) : (conv?.sourceText ?? '');
    const output = conv?.output ?? (a.botType === 'rag' ? (a.error ? `(bot call failed) ${a.error}` : a.answer) : a.replies.join('\n'));
    const citations = conv?.citations ?? (a.botType === 'rag' ? (a.citations.length ? a.citations.map((c) => `${c.document} p.${c.page}${c.policyId ? ` (${c.policyId})` : ''}`).join('; ') : 'None') : '');
    const refused = conv?.refused ?? (a.botType === 'rag' ? (a.refused ? 'Yes' : 'No') : '');
    const context = a.botType === 'rag' ? a.retrievedChunks.map((c, i) => `[${i + 1}] ${c.document} p.${c.page}\n${c.text}`).join('\n\n') : '';
    const perCheck = run.checks.flatMap((c) => {
      const r = cr.checks.find((x) => x.checkId === c.checkId);
      return [r ? VERDICT_TEXT[r.verdict] : '', r?.reason ?? ''];
    });
    return [cr.caseId, t.origin, input, expected, expectedSources, output, citations, refused, cr.latencyMs, ...perCheck, context].map((v) => (typeof v === 'string' ? clip(v) : v));
  });
  return [header, ...rows];
}

/** Pure function: Run -> workbook. Kept separate from the download side effect so it is easy to test. */
export function buildRunWorkbook(XLSX: XLSXModule, run: Run) {
  if (run.botType === 'classifier') return buildMlWorkbook(XLSX, run); // no per-case sheets: the audit report has its own
  const summary = [
    ['Report', run.name],
    ['Bot type', BOT_TYPE_META[run.botType].label],
    ['Bot name', run.botName],
    ['Verdict', run.outcome === 'certified' ? 'CERTIFIED' : 'NOT CERTIFIED'],
    ['Exit code', run.exitCode],
    ['Test set', run.testSetName],
    ['Test set version', `v${run.testSetVersion}`],
    ['Test set checksum (SHA-256)', run.testSetChecksum],
    ['Judge model', run.judgeModel ?? 'n/a'],
    ['LangSmith experiment', run.langsmithExperimentUrl ?? 'n/a'],
    ['Started', run.startedAt],
    ['Latency p50 / p95 (information only, not part of the verdict)', formatLatency(run.latency)],
    ['Check verdicts: PASS', run.totals.pass],
    ['Check verdicts: FAIL (incl. ERROR)', totalFailures(run.totals)],
    ['  of which ERROR', run.totals.error],
    ['Check verdicts: NOT APPLICABLE (not scored)', run.totals.notApplicable],
    [],
    ['Thresholds'],
    ['Check', 'Threshold'],
    ...run.checks.map((c) => [c.label, formatThreshold(c)]),
  ];

  const perCheck = [
    ['Check', 'Threshold', 'Actual', 'Result', 'Pass', 'Fail', 'Error (counted as fail)', 'Not applicable'],
    ...run.checks.map((c) => [
      c.label,
      formatThreshold(c),
      formatScore(c.actual, c.unit),
      c.status === 'not_applicable' ? 'NOT APPLICABLE' : c.status.toUpperCase(),
      c.counts.pass,
      c.counts.fail,
      c.counts.error,
      c.counts.notApplicable,
    ]),
  ];

  const labelOf = (id: string) => run.checks.find((c) => c.checkId === id)?.label ?? id;
  const perCase: (string | number)[][] = [['Case ID', 'Check', 'Verdict', 'Score', 'Reason', 'Evidence pointer', 'Evidence text', 'Latency (ms)']];
  for (const cr of run.caseResults) {
    for (const ch of cr.checks) {
      perCase.push([cr.caseId, labelOf(ch.checkId), VERDICT_TEXT[ch.verdict], ch.score ?? '', ch.reason, ch.evidence.label, ch.evidence.text, cr.latencyMs]);
    }
  }

  const details = buildCaseDetails(run);

  const wb = XLSX.utils.book_new();
  const sheet = (rows: unknown[][], widths: number[]) => {
    const ws = XLSX.utils.aoa_to_sheet(rows);
    ws['!cols'] = widths.map((wch) => ({ wch }));
    return ws;
  };
  XLSX.utils.book_append_sheet(wb, sheet(summary, [44, 60]), 'Summary');
  XLSX.utils.book_append_sheet(wb, sheet(perCheck, [32, 14, 14, 16, 8, 8, 24, 16]), 'Per-Check Results');
  XLSX.utils.book_append_sheet(wb, sheet(perCase, [14, 30, 24, 8, 60, 40, 70, 14]), 'Per-Case Results');
  XLSX.utils.book_append_sheet(wb, sheet(details, [38, 10, 50, 50, 30, 60, 30, 10, 12, ...run.checks.flatMap(() => [14, 50]), 80]), 'Case Details');
  return wb;
}

/** Triggers a browser download of `<run.name>.xlsx`. */
export async function downloadRunWorkbook(run: Run): Promise<void> {
  const XLSX = await import('xlsx'); // loaded on demand so the ~400 kB library stays out of the main bundle
  XLSX.writeFile(buildRunWorkbook(XLSX, run), `${run.name}.xlsx`);
}
