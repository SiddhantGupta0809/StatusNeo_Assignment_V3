import type { Bot, ChatMessage, ChatReply, ClassifierInput, ClassifierPrediction } from '@/types';
import { delay } from './delay';
import { callChatEndpoint } from './botChatService';
import { mockClassify } from './mock/chat';

// NOTE: these still return canned replies. They take the whole `Bot` (not just an id) because bots now
// come from the API, and the real implementation will POST to `bot.endpointUrl` (which can be null).

/** POST {bot.endpointUrl} { message, history } -> ChatReply (RAG and conversational bots). */
export async function sendMessage(bot: Bot, message: string, history: ChatMessage[] = []): Promise<ChatReply> {
  if (bot.type === 'classifier') throw new Error('Classifier bots do not support chat. Use classifyDocument().');
  // RAG and conversational bots call their real endpoint. RAG also asks for the retrieved chunks to show in the Playground.
  return callChatEndpoint(bot, message, history, bot.type === 'rag');
}

/** POST {bot.endpointUrl} { text | file } -> ClassifierPrediction (Classifier bots) */
export async function classifyDocument(bot: Bot, input: ClassifierInput): Promise<ClassifierPrediction> {
  if (bot.type !== 'classifier') throw new Error('Only classifier bots support classifyDocument().');
  if (!input.text?.trim() && !input.fileName) throw new Error('Provide document text or a file.');
  await delay(400);
  return mockClassify(input);
}
