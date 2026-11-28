import { FileText } from 'lucide-react';
import type { SourceRef } from '@/types';
import { formatCitation } from '@/lib/format';

export function CitationList({ citations }: { citations: SourceRef[] }) {
  if (citations.length === 0) return null;
  return (
    <div className="mt-2 border-t pt-2">
      <p className="text-xs font-semibold text-muted-foreground">Sources</p>
      <ul className="mt-1 flex flex-wrap gap-1.5">
        {citations.map((c, i) => (
          <li key={i} className="inline-flex items-center gap-1 rounded-md border bg-card px-2 py-1 text-xs">
            <FileText className="h-3 w-3" aria-hidden />
            {c.url ? <a href={c.url} target="_blank" rel="noreferrer" className="text-primary hover:underline">{formatCitation(c)}</a> : formatCitation(c)}
            {c.sourceType && (
              <span className={c.sourceType === 'official' ? 'rounded bg-green-100 px-1.5 text-[10px] font-semibold text-green-900' : 'rounded bg-amber-100 px-1.5 text-[10px] font-semibold text-amber-900'}>
                {c.sourceType === 'official' ? 'Official' : 'Third-party'}
              </span>
            )}
          </li>
        ))}
      </ul>
    </div>
  );
}
