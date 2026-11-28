import type { BotType, CheckDefinition } from '@/types';
import { apiGet } from './http';

interface CheckDefinitionDto extends CheckDefinition { botType: BotType }

/** GET /api/v1/check-definitions?botType= -> CheckDefinition[]. The thresholds live in the database. */
export async function getThresholds(botType: BotType): Promise<CheckDefinition[]> {
  const rows = await apiGet<CheckDefinitionDto[]>('/api/v1/check-definitions', { botType });
  return rows.map(({ botType: _botType, ...def }) => def);
}
