import type { Run, RunConfig, RunProgress, RunSummary } from '@/types';
import { delay, clone } from './delay';
import { getDb, scriptFor } from './mock/store';
import { buildRun } from './mock/runBuilder';

const toSummary = (r: Run): RunSummary => ({ id: r.id, name: r.name, botType: r.botType, botName: r.botName, outcome: r.outcome, startedAt: r.startedAt });

/**
 * POST /runs { botType, botId, testSetId } -> Run
 * Real backend: start a job and stream progress (SSE/WebSocket/polling); resolve with the final Run.
 * The mock simulates progress by calling `onProgress` once per case.
 */
export async function runTest(config: RunConfig, onProgress?: (p: RunProgress) => void): Promise<Run> {
  const db = getDb();
  const bot = db.bots.find((b) => b.id === config.botId);
  const testSet = db.testSets.find((t) => t.id === config.testSetId);
  if (!bot) throw new Error('Select a bot to test.');
  if (!testSet) throw new Error('Select a test set.');
  // AUDIT RULES (kept in the service too, not just the UI):
  if (testSet.status !== 'published') throw new Error('Only published test sets can be run.');
  if (bot.type !== testSet.botType || bot.type !== config.botType)
    throw new Error('A test set can only run against bots of its own type.');

  const total = testSet.cases.length;
  for (let i = 1; i <= total; i++) {
    await delay(220);
    onProgress?.({ current: i, total });
  }
  const run = buildRun({
    id: `run-${String(db.runs.length + 1).padStart(3, '0')}`,
    bot, testSet, startedAt: new Date(), durationSec: Math.max(1, Math.round(total * 0.3)), script: scriptFor(bot, testSet),
  });
  db.runs.unshift(run);
  return clone(run);
}

/** GET /runs -> RunSummary[] (newest first) */
export async function getRuns(): Promise<RunSummary[]> {
  await delay();
  return getDb().runs.map(toSummary);
}

/** GET /runs/{runId} -> Run */
export async function getRun(runId: string): Promise<Run> {
  await delay(300);
  const run = getDb().runs.find((r) => r.id === runId);
  if (!run) throw new Error(`Run ${runId} not found`);
  return clone(run);
}
