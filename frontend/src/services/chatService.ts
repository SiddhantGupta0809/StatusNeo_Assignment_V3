import type { ChatMessage, ChatReply, ClassifierInput, ClassifierPrediction } from '@/types';
import { delay } from './delay';
import { getDb } from './mock/store';
import { mockChatReply, mockClassify } from './mock/chat';

const findBot = (botId: string) => {
  const bot = getDb().bots.find((b) => b.id === botId);
  if (!bot) throw new Error(`Bot ${botId} not found`);
  return bot;
};

/** POST {bot.endpointUrl} { message, history } -> ChatReply (RAG + Conversational bots) */
export async function sendMessage(botId: string, message: string, history: ChatMessage[] = []): Promise<ChatReply> {
  const bot = findBot(botId);
  if (bot.type === 'classifier') throw new Error('Classifier bots do not support chat. Use classifyDocument().');
  await delay(500);
  return mockChatReply(bot, message, history);
}

/** POST {bot.endpointUrl} { text | file } -> ClassifierPrediction (Classifier bots) */
export async function classifyDocument(botId: string, input: ClassifierInput): Promise<ClassifierPrediction> {
  const bot = findBot(botId);
  if (bot.type !== 'classifier') throw new Error('Only classifier bots support classifyDocument().');
  if (!input.text?.trim() && !input.fileName) throw new Error('Provide document text or a file.');
  await delay(400);
  return mockClassify(input);
}
