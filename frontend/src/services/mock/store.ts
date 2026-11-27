/**
 * MOCK ONLY. A tiny in-memory "database" that lives for the browser session.
 * Services read/write through here; components never touch it.
 */
import type { Bot, BotType, Run, TestSet } from '@/types';
import { MOCK_BOTS } from './bots';
import { seedTestSets } from './testSets';
import { buildRun, type CaseScript, type RunScript } from './runBuilder';
import { CLF_GOOD, CLF_WEAK, CONV_GOOD, CONV_WEAK, RAG_GOOD, RAG_WEAK } from './runScripts';
import { fakeSha256 } from './fakeHash';

interface Db { bots: Bot[]; testSets: TestSet[]; runs: Run[] }

const WEAK_BOT_IDS = new Set(['bot-rag-2', 'bot-conv-2', 'bot-clf-2']);
const SCRIPTS: Record<BotType, { good: RunScript; weak: RunScript }> = {
  rag: { good: RAG_GOOD, weak: RAG_WEAK },
  conversational: { good: CONV_GOOD, weak: CONV_WEAK },
  classifier: { good: CLF_GOOD, weak: CLF_WEAK },
};

/** Recompute derived summary fields. Real backend: computed server-side. */
export function refreshSummary(ts: TestSet): void {
  ts.caseCount = ts.cases.length;
  ts.reviewedCount = ts.cases.filter((c) => c.reviewed).length;
  ts.checksum = fakeSha256(`${ts.id}|${ts.version}|${JSON.stringify(ts.cases)}`);
  ts.updatedAt = new Date().toISOString();
}

/** Pick the scripted outcome for a bot. Cases without a script get a default (weak bots default to slow). */
export function scriptFor(bot: Bot, testSet: TestSet): RunScript {
  const weak = WEAK_BOT_IDS.has(bot.id);
  const base = SCRIPTS[bot.type][weak ? 'weak' : 'good'];
  const fallback: CaseScript = { latencyMs: weak ? 3800 : 1500 };
  return { ...Object.fromEntries(testSet.cases.map((c) => [c.id, fallback])), ...base };
}

const at = (y: number, m: number, d: number, hh: number, mm: number, ss: number) => new Date(y, m - 1, d, hh, mm, ss);

function init(): Db {
  const testSets = seedTestSets();
  const keepStamp = new Map(testSets.map((t) => [t.id, t.updatedAt]));
  testSets.forEach((t) => { refreshSummary(t); t.updatedAt = keepStamp.get(t.id)!; });
  const bots = MOCK_BOTS;

  const specs: [string, string, string, Date, number][] = [
    ['run-001', 'bot-rag-1', 'ts-rag-1', at(2026, 11, 27, 14, 30, 0), 41],
    ['run-002', 'bot-rag-2', 'ts-rag-1', at(2026, 11, 26, 11, 5, 12), 58],
    ['run-003', 'bot-rag-1', 'ts-rag-1', at(2026, 11, 20, 10, 15, 42), 39],
    ['run-004', 'bot-conv-1', 'ts-conv-1', at(2026, 11, 25, 16, 42, 8), 33],
    ['run-005', 'bot-conv-2', 'ts-conv-1', at(2026, 11, 24, 9, 20, 31), 47],
    ['run-006', 'bot-clf-1', 'ts-clf-1', at(2026, 11, 23, 13, 10, 55), 12],
    ['run-007', 'bot-clf-2', 'ts-clf-1', at(2026, 11, 22, 15, 48, 3), 15],
    ['run-008', 'bot-conv-1', 'ts-conv-1', at(2026, 11, 18, 12, 0, 0), 35],
  ];
  const runs = specs.map(([id, botId, tsId, startedAt, durationSec]) => {
    const bot = bots.find((b) => b.id === botId)!;
    const testSet = testSets.find((t) => t.id === tsId)!;
    return buildRun({ id, bot, testSet, startedAt, durationSec, script: scriptFor(bot, testSet) });
  });
  runs.sort((a, b) => b.startedAt.localeCompare(a.startedAt));
  return { bots, testSets, runs };
}

let db: Db | undefined;
export const getDb = (): Db => (db ??= init());
