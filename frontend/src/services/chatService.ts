import type { Bot, ChatMessage, ChatReply } from '@/types';
import { callChatEndpoint } from './botChatService';

// These take the whole `Bot` (not just an id) because bots come from the API and the endpoint URL can be null.

/** POST {bot.endpointUrl} { message, history } -> ChatReply (RAG and conversational bots). */
export async function sendMessage(bot: Bot, message: string, history: ChatMessage[] = []): Promise<ChatReply> {
  if (bot.type === 'classifier') throw new Error('Classifier bots do not support chat. Use predictRow().');
  // RAG and conversational bots call their real endpoint. RAG also asks for the retrieved chunks to show in the Playground.
  return callChatEndpoint(bot, message, history, bot.type === 'rag');
}
