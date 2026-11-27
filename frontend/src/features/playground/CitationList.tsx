import { FileText } from 'lucide-react';
import type { SourceRef } from '@/types';

export function CitationList({ citations }: { citations: SourceRef[] }) {
  if (citations.length === 0) return null;
  return (
    <div className="mt-2 border-t pt-2">
      <p className="text-xs font-semibold text-muted-foreground">Sources</p>
      <ul className="mt-1 flex flex-wrap gap-1.5">
        {citations.map((c, i) => (
          <li key={i} className="inline-flex items-center gap-1 rounded-md border bg-card px-2 py-1 text-xs">
            <FileText className="h-3 w-3" aria-hidden />{c.document}, page {c.page}
          </li>
        ))}
      </ul>
    </div>
  );
}
