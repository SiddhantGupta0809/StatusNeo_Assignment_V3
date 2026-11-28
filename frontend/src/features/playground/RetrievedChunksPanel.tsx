import { useState } from 'react';
import { ChevronDown, ChevronRight } from 'lucide-react';
import type { ChatMessage } from '@/types';
import { cn } from '@/lib/cn';
import { formatPages, sentToModelIds, snippet } from '@/lib/retrieval';

/**
 * The chunks a RAG bot retrieved for one answer, in rank order, with the ones that reached the language model tagged.
 * Chunk text comes from the bot, so it is rendered as plain text only.
 */
export function RetrievedChunksPanel({ message }: { message: ChatMessage }) {
  const [open, setOpen] = useState(false);
  const [expanded, setExpanded] = useState<number>();
  const chunks = message.retrieved;
  if (chunks === undefined) return null;
  const sent = sentToModelIds(message.context);

  return (
    <div className="mt-2 border-t pt-2 text-xs">
      <button onClick={() => setOpen(!open)} aria-expanded={open} className="flex items-center gap-1 font-semibold text-muted-foreground hover:text-foreground">
        {open ? <ChevronDown className="h-3.5 w-3.5" aria-hidden /> : <ChevronRight className="h-3.5 w-3.5" aria-hidden />}
        Retrieved chunks ({chunks.length})
        {message.refused && <span className="ml-1 rounded bg-amber-100 px-1.5 text-[10px] text-amber-900">Refused</span>}
      </button>
      {open && (
        chunks.length === 0
          ? <p className="mt-2 text-muted-foreground">No chunks were retrieved.</p>
          : (
            <ol className="mt-2 space-y-1.5">
              {chunks.map((c, i) => (
                <li key={`${c.chunkId}-${i}`} className="rounded-md border bg-card p-2">
                  <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
                    <span className="font-mono font-semibold">#{i + 1}</span>
                    <span>similarity {c.similarity.toFixed(2)}</span>
                    <span>{formatPages(c)}</span>
                    {c.sectionPath && <span className="text-muted-foreground">{c.sectionPath}</span>}
                    {sent.has(c.chunkId) && <span className="rounded bg-green-100 px-1.5 text-[10px] font-semibold text-green-900">Sent to the model</span>}
                  </div>
                  <p className={cn('mt-1 whitespace-pre-wrap text-muted-foreground', expanded !== i && 'line-clamp-2')}>{expanded === i ? c.text : snippet(c.text)}</p>
                  {c.text.length > 160 && (
                    <button onClick={() => setExpanded(expanded === i ? undefined : i)} className="mt-1 text-primary hover:underline">{expanded === i ? 'Show less' : 'Show full chunk'}</button>
                  )}
                </li>
              ))}
            </ol>
          )
      )}
    </div>
  );
}
