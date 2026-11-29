import type { CheckResult } from '@/types';
import { Card, CardHeader, CardTitle } from '@/components/ui/Card';
import { Table, TableWrap, Td, Th } from '@/components/ui/Table';
import { VerdictBadge } from '@/components/common/VerdictBadge';
import { formatInterval, formatScore, formatThreshold } from '@/lib/format';
import { decidedByText } from './mlFormat';

/** The checks with their 95% interval and the bound that decided the verdict (the conservative one). */
export function MlCheckTable({ checks }: { checks: CheckResult[] }) {
  return (
    <Card>
      <CardHeader><CardTitle>Per-check summary</CardTitle></CardHeader>
      <TableWrap>
        <Table>
          <thead><tr><Th>Check</Th><Th>Threshold</Th><Th>Value</Th><Th>95% CI</Th><Th>Decided by</Th><Th>Result</Th></tr></thead>
          <tbody>
            {checks.map((c) => (
              <tr key={c.checkId}>
                <Td className="font-medium">{c.label}</Td>
                <Td>{formatThreshold(c)}</Td>
                <Td className="tabular-nums">{formatScore(c.actual, c.unit)}</Td>
                <Td className="tabular-nums">{formatInterval(c.ci, c.unit)}</Td>
                <Td className="text-xs">{decidedByText(c)}</Td>
                <Td><VerdictBadge verdict={c.status} explainError /></Td>
              </tr>
            ))}
          </tbody>
        </Table>
      </TableWrap>
      <p className="px-4 pb-3 pt-2 text-xs text-muted-foreground">
        A check passes only if the interval's worse end meets the threshold: the lower bound for higher-is-better checks, the upper bound for lower-is-better ones. Drift has no interval, so its value decides.
      </p>
    </Card>
  );
}
