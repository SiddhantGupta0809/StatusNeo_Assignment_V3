import { FileSearch, FileText, ScrollText } from 'lucide-react';
import type { Evidence } from '@/types';
import { HighlightedText } from '@/components/common/HighlightedText';

const ICON = { response_excerpt: FileText, retrieved_chunk: FileSearch, log_line: ScrollText } as const;

/** Evidence with the relevant part highlighted. `label` doubles as the "pointer to evidence" shown in tables. */
export function EvidenceBlock({ evidence }: { evidence: Evidence }) {
  const Icon = ICON[evidence.kind];
  return (
    <figure className="rounded-md border bg-background">
      <figcaption className="flex items-center gap-2 border-b px-3 py-1.5 text-xs font-semibold text-muted-foreground"><Icon className="h-3.5 w-3.5" aria-hidden />{evidence.label}</figcaption>
      <pre className="whitespace-pre-wrap break-words p-3 font-mono text-xs leading-relaxed"><HighlightedText text={evidence.text} highlight={evidence.highlight} /></pre>
    </figure>
  );
}
