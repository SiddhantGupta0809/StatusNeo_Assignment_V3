/**
 * Mock bot source. Test Arena and Reports still use this until they are migrated to the API.
 * (The Playground uses botService.ts, which calls the real UI API.)
 */
import { BOT_TYPES, type Bot, type BotType, type BotTypeInfo } from '@/types';
import { BOT_TYPE_META } from '@/config/botTypes';
import { delay, clone } from './delay';
import { getDb } from './mock/store';

export async function getMockBotTypes(): Promise<BotTypeInfo[]> {
  await delay(100);
  return BOT_TYPES.map((code, i) => ({ id: String(i + 1), code, name: BOT_TYPE_META[code].label, description: BOT_TYPE_META[code].description }));
}

export async function getMockBots(botType?: BotType): Promise<Bot[]> {
  await delay();
  return clone(getDb().bots.filter((b) => !botType || b.type === botType));
}

export async function getMockBot(botId: string): Promise<Bot> {
  await delay(150);
  const bot = getDb().bots.find((b) => b.id === botId);
  if (!bot) throw new Error(`Bot ${botId} not found`);
  return clone(bot);
}
