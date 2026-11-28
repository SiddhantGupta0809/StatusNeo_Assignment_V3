import { BOT_TYPES, type Bot, type BotType, type BotTypeInfo } from '@/types';
import { apiGet } from './http';

/** Keep only codes this UI knows how to render; warn about the rest instead of crashing. */
function isKnownType(code: string, context: string): code is BotType {
  const known = (BOT_TYPES as readonly string[]).includes(code);
  if (!known) console.warn(`Ignoring unknown bot type code "${code}" (${context}).`);
  return known;
}

/** GET /api/v1/bot-types -> BotTypeInfo[] (active types; unknown codes are ignored) */
export async function getBotTypes(): Promise<BotTypeInfo[]> {
  const rows = await apiGet<{ id: string; code: string; name: string; description: string | null }[]>('/api/v1/bot-types');
  return rows.filter((r) => isKnownType(r.code, 'bot-types')).map((r) => ({ ...r, code: r.code as BotType }));
}

/** GET /api/v1/bots?type={code} -> Bot[] (active bots) */
export async function getBots(botType?: BotType): Promise<Bot[]> {
  const rows = await apiGet<Bot[]>('/api/v1/bots', { type: botType });
  return rows.filter((b) => isKnownType(b.type, `bot ${b.id}`));
}

/** GET /api/v1/bots/{botId} -> Bot (404 -> ApiError "Bot not found") */
export async function getBot(botId: string): Promise<Bot> {
  return apiGet<Bot>(`/api/v1/bots/${encodeURIComponent(botId)}`);
}
