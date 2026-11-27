import { ListChecks } from 'lucide-react';
import type { CheckDefinition } from '@/types';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/Card';
import { formatThreshold } from '@/lib/format';

/** Shows ONLY the checks (and thresholds) that apply to the selected bot type. */
export function CheckList({ checks }: { checks: CheckDefinition[] }) {
  return (
    <Card>
      <CardHeader><CardTitle className="flex items-center gap-2"><ListChecks className="h-4 w-4" aria-hidden />Checks and thresholds for this bot type</CardTitle></CardHeader>
      <CardContent>
        <ul className="grid gap-3 sm:grid-cols-2">
          {checks.map((c) => (
            <li key={c.id} className="rounded-md border bg-background p-3">
              <p className="flex items-center justify-between gap-2 text-sm font-semibold">{c.label}<span className="rounded bg-muted px-2 py-0.5 text-xs font-mono">{formatThreshold(c)}</span></p>
              <p className="mt-1 text-xs text-muted-foreground">{c.description}</p>
            </li>
          ))}
        </ul>
        <p className="mt-3 text-xs text-muted-foreground">Thresholds are loaded from <code>src/config/thresholds.config.json</code> (keyed by bot type).</p>
      </CardContent>
    </Card>
  );
}
