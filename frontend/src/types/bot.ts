/** The three kinds of AI system the app can audit. Used as a discriminator everywhere. */
export type BotType = 'rag' | 'conversational' | 'classifier';

export const BOT_TYPES: readonly BotType[] = ['rag', 'conversational', 'classifier'] as const;

export interface Bot {
  id: string;
  name: string;
  type: BotType;
  description: string;
  /** Endpoint URL from the bot registry. `null` = not configured yet. */
  endpointUrl: string | null;
}

/** A bot type as returned by GET /api/v1/bot-types. `code` is what the UI switches on. */
export interface BotTypeInfo {
  id: string;
  code: BotType;
  name: string;
  description: string | null;
}
