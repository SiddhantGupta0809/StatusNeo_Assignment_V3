import { Timer } from 'lucide-react';
import type { LatencySummary } from '@/types';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/Card';
import { formatMs } from '@/lib/format';

/** p50 and p95 ONLY. The app never shows an average latency. */
export function LatencyCard({ latency }: { latency: LatencySummary }) {
  return (
    <Card>
      <CardHeader><CardTitle className="flex items-center gap-2"><Timer className="h-4 w-4" aria-hidden />Latency</CardTitle></CardHeader>
      <CardContent className="grid grid-cols-2 gap-4">
        <div><p className="text-xs font-semibold text-muted-foreground">p50 (median)</p><p className="text-2xl font-bold tabular-nums">{formatMs(latency.p50)}</p></div>
        <div><p className="text-xs font-semibold text-muted-foreground">p95</p><p className="text-2xl font-bold tabular-nums">{formatMs(latency.p95)}</p></div>
      </CardContent>
    </Card>
  );
}
