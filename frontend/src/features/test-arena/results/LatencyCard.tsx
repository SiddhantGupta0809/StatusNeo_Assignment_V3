import { Timer } from 'lucide-react';
import type { LatencySummary } from '@/types';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/Card';
import { formatLatency, formatMs } from '@/lib/format';

/**
 * Latency is reported as p50 / p95 and NEVER as an average.
 * It is information only: it is not a check and has no effect on the verdict.
 */
export function LatencyCard({ latency }: { latency: LatencySummary }) {
  return (
    <Card>
      <CardHeader><CardTitle className="flex items-center gap-2"><Timer className="h-4 w-4" aria-hidden />Latency (p50 / p95)</CardTitle></CardHeader>
      <CardContent className="space-y-3">
        <p className="text-xl font-bold tabular-nums" aria-label={`Latency p50 / p95: ${formatLatency(latency)}`}>{formatLatency(latency)}</p>
        <dl className="grid grid-cols-2 gap-3">
          <div><dt className="text-xs font-semibold text-muted-foreground">p50 (median)</dt><dd className="text-sm tabular-nums">{formatMs(latency.p50)}</dd></div>
          <div><dt className="text-xs font-semibold text-muted-foreground">p95</dt><dd className="text-sm tabular-nums">{formatMs(latency.p95)}</dd></div>
        </dl>
        <p className="text-xs text-muted-foreground">For information only. Latency is not a pass/fail check and does not affect the verdict.</p>
      </CardContent>
    </Card>
  );
}
