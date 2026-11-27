import thresholds from '@/config/thresholds.config.json';
import type { BotType, CheckDefinition, ThresholdsConfig } from '@/types';
import { delay, clone } from './delay';

/**
 * GET /thresholds/{botType} -> CheckDefinition[]
 * Mock source: src/config/thresholds.config.json (keyed by bot type).
 */
export async function getThresholds(botType: BotType): Promise<CheckDefinition[]> {
  await delay(200);
  return clone((thresholds as ThresholdsConfig)[botType].checks);
}
