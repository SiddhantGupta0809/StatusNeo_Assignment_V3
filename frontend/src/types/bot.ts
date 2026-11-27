/** The three kinds of AI system the app can audit. Used as a discriminator everywhere. */
export type BotType = 'rag' | 'conversational' | 'classifier';

export const BOT_TYPES: readonly BotType[] = ['rag', 'conversational', 'classifier'] as const;

export interface Bot {
  id: string;
  name: string;
  type: BotType;
  description: string;
  /** Mocked endpoint URL; the real one will come from the backend registry. */
  endpointUrl: string;
}
