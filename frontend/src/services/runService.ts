import type { Run, RunConfig, RunSummary } from '@/types';
import { apiGet, enginePost } from './http';

/**
 * POST {engine}/evals/runs { botId, testSetId } -> { runId, name }
 * The Engine calls the bot for every case, scores the answers (LangSmith evaluators + an LLM judge) in the
 * background and saves the result. Poll getRun(runId) for progress.
 */
export function startRun(config: RunConfig): Promise<{ runId: string; name: string }> {
  if (!config.botId) return Promise.reject(new Error('Select a bot to test.'));
  if (!config.testSetId) return Promise.reject(new Error('Select a test set.'));
  return enginePost('/evals/runs', { botId: config.botId, testSetId: config.testSetId });
}

/** GET /api/v1/runs -> RunSummary[] (newest first) */
export const getRuns = () => apiGet<RunSummary[]>('/api/v1/runs');

/** GET /api/v1/runs/{runId} -> Run (includes status and progress while it is still running) */
export const getRun = (runId: string) => apiGet<Run>(`/api/v1/runs/${runId}`);
