import type { Run, RunReport } from '@/types';
import { BOT_TYPE_META } from '@/config/botTypes';
import { formatLatency, formatScore, formatThreshold } from './format';
import { totalFailures } from './verdict';

type XLSXModule = typeof import('xlsx');
type Cell = string | number | null;

const VERDICT_TEXT = { pass: 'PASS', fail: 'FAIL', not_applicable: 'NOT APPLICABLE', error: 'ERROR (counted as FAIL)' } as const;
const BOUND_TEXT = { lower: 'lower bound', upper: 'upper bound', point: 'value' } as const;
/** Numbers are written as numbers (so they can be sorted and charted), rounded to 4 decimals. */
const n = (v: number | null | undefined): Cell => (v === null || v === undefined ? null : Math.round(v * 10000) / 10000);

function summarySheet(run: Run, r: RunReport): Cell[][] {
  return [
    ['Report', run.name],
    ['Bot type', BOT_TYPE_META[run.botType].label],
    ['Bot name', run.botName],
    ['Verdict', run.outcome === 'certified' ? 'CERTIFIED' : 'NOT CERTIFIED'],
    ['Exit code', run.exitCode],
    ['Test set', run.testSetName],
    ['Test set version', `v${run.testSetVersion}`],
    ['Test set checksum (SHA-256)', run.testSetChecksum],
    ['Model', r.model?.displayName ?? r.model?.slug ?? 'not published by the bot'],
    ['Model version served', r.model?.servedVersion ?? r.model?.modelVersion ?? 'n/a'],
    ['Trained at', r.model?.trainedAt ?? 'n/a'],
    ['Libraries', r.model?.versions ? Object.entries(r.model.versions).map(([k, v]) => `${k} ${v}`).join(', ') : 'n/a'],
    ['Scoring dataset', `${r.datasets.scoring.name} (${r.datasets.scoring.rows} rows)`],
    ['Scoring dataset checksum (SHA-256)', r.datasets.scoring.sha256],
    ['Current dataset', `${r.datasets.current.name} (${r.datasets.current.rows} rows)`],
    ['Current dataset checksum (SHA-256)', r.datasets.current.sha256],
    ['Declared sensitive attributes', r.settings.sensitiveAttributes.length ? r.settings.sensitiveAttributes.join(', ') : 'none (fairness not applicable)'],
    ['Decision threshold', r.settings.threshold ?? 'not published'],
    ['Positive label', r.settings.positiveLabel],
    ['Bootstrap resamples / seed', `${r.settings.bootstrapResamples} / ${r.settings.seed}`],
    ['Smallest group assessed', `${r.settings.minGroupRows} rows and ${r.settings.minGroupPositives} true positives`],
    ['Latency p50 / p95 of the scoring calls (information only, not part of the verdict)', formatLatency(run.latency)],
    ['Check verdicts: PASS', run.totals.pass],
    ['Check verdicts: FAIL (incl. ERROR)', totalFailures(run.totals)],
    ['  of which ERROR', run.totals.error],
    ['Check verdicts: NOT APPLICABLE (not scored)', run.totals.notApplicable],
    ['Notes', r.notes ?? ''],
    ['Error', r.error ?? ''],
    [],
    ['Thresholds'],
    ['Check', 'Threshold'],
    ...run.checks.map((c): Cell[] => [c.label, formatThreshold(c)]),
  ];
}

const perCheckSheet = (run: Run): Cell[][] => [
  ['Check', 'Threshold', 'Value', 'CI lower (95%)', 'CI upper (95%)', 'Decided by', 'Result'],
  ...run.checks.map((c): Cell[] => [c.label, formatThreshold(c), formatScore(c.actual, c.unit), n(c.ci?.lower), n(c.ci?.upper),
    c.decidedBy && c.status !== 'not_applicable' && c.status !== 'error' ? BOUND_TEXT[c.decidedBy] : '', VERDICT_TEXT[c.status]]),
];

function calibrationSheet(r: RunReport): Cell[][] {
  if (!r.calibration) return [['Calibration was not computed (the model could not be scored).']];
  const { ece, brier, bins } = r.calibration;
  return [
    ['Expected calibration error (ECE)', n(ece.estimate), 'CI lower', n(ece.lower), 'CI upper', n(ece.upper)],
    ['Brier score', n(brier)],
    [],
    ['Bin from', 'Bin to', 'Rows', 'Mean predicted', 'Observed rate'],
    ...bins.map((b): Cell[] => [b.lower, b.upper, b.count, n(b.meanPredicted), n(b.observedRate)]),
  ];
}

function fairnessSheet(r: RunReport): Cell[][] {
  if (!r.fairness) return [['Fairness was not computed (the model could not be scored).']];
  if (r.fairness.declared.length === 0) return [['No sensitive attribute was declared: fairness is NOT APPLICABLE.']];
  const rows: Cell[][] = [['Attribute', 'Group', 'Rows', 'True positives', 'Selection rate', 'True-positive rate', 'Assessed']];
  for (const a of r.fairness.attributes) for (const g of a.groups) rows.push([a.attribute, g.group, g.rows, g.positives, n(g.selectionRate), n(g.tpr), g.assessed ? 'yes' : 'too small to assess']);
  rows.push([], ['Attribute', 'Measure', 'Estimate', 'CI lower (95%)', 'CI upper (95%)', 'Worst attribute for this check']);
  for (const a of r.fairness.attributes) {
    rows.push([a.attribute, 'Selection-rate ratio', n(a.ratio?.estimate), n(a.ratio?.lower), n(a.ratio?.upper), r.fairness.worst.ratio === a.attribute ? 'yes' : '']);
    rows.push([a.attribute, 'Equal-opportunity gap', n(a.gap?.estimate), n(a.gap?.lower), n(a.gap?.upper), r.fairness.worst.gap === a.attribute ? 'yes' : '']);
  }
  return rows;
}

function driftSheet(r: RunReport): Cell[][] {
  if (!r.drift || r.drift.features.length === 0) return [[r.drift?.error ?? 'Drift was not computed.']];
  const rows: Cell[][] = [['Feature', 'PSI', 'Reading', 'Bin', 'Training share', 'Current share']];
  for (const f of r.drift.features) for (const b of f.bins) rows.push([f.feature, n(f.psi), f.reading, b.label, n(b.reference), n(b.current)]);
  return rows;
}

const findingsSheet = (run: Run, r: RunReport): Cell[][] => [
  ['Check', 'Result', 'Finding'],
  ...r.findings.map((f): Cell[] => [run.checks.find((c) => c.checkId === f.checkId)?.label ?? f.checkId, VERDICT_TEXT[f.status], f.text]),
];

/** The classifier workbook: Summary, Per-Check Results (with the interval), Calibration, Fairness, Drift, Findings. No per-case sheet. */
export function buildMlWorkbook(XLSX: XLSXModule, run: Run) {
  const r = run.report;
  if (!r) throw new Error('This run has no audit report to export.');
  const wb = XLSX.utils.book_new();
  const add = (name: string, rows: Cell[][], widths: number[]) => {
    const ws = XLSX.utils.aoa_to_sheet(rows);
    ws['!cols'] = widths.map((wch) => ({ wch }));
    XLSX.utils.book_append_sheet(wb, ws, name);
  };
  add('Summary', summarySheet(run, r), [60, 70]);
  add('Per-Check Results', perCheckSheet(run), [28, 14, 12, 16, 16, 14, 24]);
  add('Calibration', calibrationSheet(r), [34, 14, 10, 16, 14, 10]);
  add('Fairness', fairnessSheet(r), [20, 24, 14, 16, 16, 20, 26]);
  add('Drift', driftSheet(r), [24, 10, 14, 30, 16, 16]);
  add('Findings', findingsSheet(run, r), [28, 24, 140]);
  return wb;
}
