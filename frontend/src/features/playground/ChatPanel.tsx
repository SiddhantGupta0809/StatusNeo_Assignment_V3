import { useEffect, useRef, useState, type FormEvent } from 'react';
import { Send, Trash2 } from 'lucide-react';
import type { Bot } from '@/types';
import { Button } from '@/components/ui/Button';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/Card';
import { EndpointLine } from './EndpointLine';
import { MessageBubble } from './MessageBubble';
import { TypingIndicator } from './TypingIndicator';
import { useChat } from './useChat';

/** Chat window used by RAG and Conversational bots. RAG replies carry citations automatically. */
export function ChatPanel({ bot }: { bot: Bot }) {
  const { messages, typing, error, send, clear } = useChat(bot);
  const [draft, setDraft] = useState('');
  const endRef = useRef<HTMLDivElement>(null);
  useEffect(() => { endRef.current?.scrollIntoView({ behavior: 'smooth' }); }, [messages, typing]);

  const submit = (e: FormEvent) => { e.preventDefault(); void send(draft); setDraft(''); };
  const hint = bot.type === 'rag' ? 'e.g. How many days of sick leave do I get?' : 'e.g. Hello! What can you help me with?';

  return (
    <Card>
      <CardHeader>
        <CardTitle>Chat with {bot.name}</CardTitle>
        <Button variant="outline" size="sm" onClick={clear} disabled={messages.length === 0}><Trash2 className="h-4 w-4" aria-hidden />Clear conversation</Button>
      </CardHeader>
      <CardContent className="space-y-3">
        <EndpointLine url={bot.endpointUrl} />
        {bot.type === 'conversational' && (
          <p role="note" className="rounded-md border border-amber-300 bg-amber-50 p-2 text-xs text-amber-950">
            This is a test bot. Answers come from a live web search and may be wrong or out of date; the official website is the final authority.
            Never share personal or account details such as OTPs, PINs, passwords or card and account numbers.
          </p>
        )}
        <div aria-live="polite" className="flex h-[26rem] flex-col gap-3 overflow-y-auto rounded-md border bg-background p-3">
          {messages.length === 0 && !typing && <p className="m-auto text-sm text-muted-foreground">No messages yet. {hint}</p>}
          {messages.map((m) => <MessageBubble key={m.id} message={m} />)}
          {typing && <TypingIndicator />}
          <div ref={endRef} />
        </div>
        {error && <p role="alert" className="text-sm text-red-800">{error}</p>}
        <form onSubmit={submit} className="flex gap-2">
          <label htmlFor="chat-input" className="sr-only">Message</label>
          <input id="chat-input" value={draft} onChange={(e) => setDraft(e.target.value)} placeholder="Type a message…" autoComplete="off" className="h-10 flex-1 rounded-md border bg-card px-3 text-sm" />
          <Button type="submit" disabled={!draft.trim() || typing}><Send className="h-4 w-4" aria-hidden />Send</Button>
        </form>
      </CardContent>
    </Card>
  );
}
