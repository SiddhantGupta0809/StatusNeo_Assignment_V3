import type { ChatMessage } from '@/types';
import { cn } from '@/lib/cn';
import { formatMs } from '@/lib/format';
import { CitationList } from './CitationList';
import { RetrievedChunksPanel } from './RetrievedChunksPanel';

export function MessageBubble({ message }: { message: ChatMessage }) {
  const mine = message.role === 'user';
  return (
    <div className={cn('flex flex-col', mine ? 'items-end' : 'items-start')}>
      <div className={cn('max-w-[85%] rounded-2xl px-4 py-2.5 text-sm', mine ? 'bg-primary text-primary-foreground' : 'bg-muted')}>
        <p className="whitespace-pre-wrap">{message.content}</p>
        {message.citations && <CitationList citations={message.citations} />}
        {!mine && <RetrievedChunksPanel message={message} />}
      </div>
      {message.latencyMs !== undefined && <span className="mt-1 text-xs text-muted-foreground">Response latency: {formatMs(message.latencyMs)}</span>}
    </div>
  );
}
