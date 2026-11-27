import { useCallback, useState } from 'react';
import type { ChatMessage } from '@/types';
import { sendMessage } from '@/services';

/** Chat state for one bot. The component that owns it is re-mounted (via `key`) when the bot changes. */
export function useChat(botId: string) {
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [typing, setTyping] = useState(false);
  const [error, setError] = useState<string>();

  const send = useCallback(async (text: string) => {
    const content = text.trim();
    if (!content || typing) return;
    const userMsg: ChatMessage = { id: crypto.randomUUID(), role: 'user', content };
    const history = [...messages, userMsg];
    setMessages(history);
    setTyping(true);
    setError(undefined);
    try {
      const reply = await sendMessage(botId, content, messages);
      setMessages([...history, { id: crypto.randomUUID(), role: 'assistant', ...reply }]);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'The bot did not respond.');
    } finally {
      setTyping(false);
    }
  }, [botId, messages, typing]);

  const clear = useCallback(() => { setMessages([]); setError(undefined); }, []);
  return { messages, typing, error, send, clear };
}
