import type { Bot, BotType } from '@/types';
import { delay, clone } from './delay';
import { getDb } from './mock/store';

/** GET /bots?type={botType} -> Bot[] */
export async function getBots(botType?: BotType): Promise<Bot[]> {
  await delay();
  const bots = getDb().bots.filter((b) => !botType || b.type === botType);
  return clone(bots);
}

/** GET /bots/{botId} -> Bot */
export async function getBot(botId: string): Promise<Bot> {
  await delay(150);
  const bot = getDb().bots.find((b) => b.id === botId);
  if (!bot) throw new Error(`Bot ${botId} not found`);
  return clone(bot);
}
