import { ArrowDownToLine } from 'lucide-react';
import type { CheckResult } from '@/types';
import { Button } from '@/components/ui/Button';
import { Card, CardHeader, CardTitle } from '@/components/ui/Card';
import { Table, TableWrap, Td, Th } from '@/components/ui/Table';
import { VerdictBadge } from '@/components/common/VerdictBadge';
import { formatScore, formatThreshold } from '@/lib/format';
import { totalFailures } from '@/lib/verdict';

interface Props {
  checks: CheckResult[];
  /** Click 1 of the two-click rule: jump to this check's failing cases. */
  onShowFailures: (checkId: string) => void;
}

export function CheckSummaryTable({ checks, onShowFailures }: Props) {
  return (
    <Card>
      <CardHeader><CardTitle>Per-check summary</CardTitle></CardHeader>
      <TableWrap>
        <Table>
          <thead><tr><Th>Check</Th><Th>Threshold</Th><Th>Actual score</Th><Th>Result</Th><Th>Cases (pass / fail / N/A)</Th><Th><span className="sr-only">Actions</span></Th></tr></thead>
          <tbody>
            {checks.map((c) => {
              const failures = totalFailures(c.counts);
              return (
                <tr key={c.checkId}>
                  <Td className="font-medium">{c.label}</Td>
                  <Td>{formatThreshold(c)}</Td>
                  <Td className="tabular-nums">{formatScore(c.actual, c.unit)}</Td>
                  <Td><VerdictBadge verdict={c.status} /></Td>
                  <Td className="text-xs">
                    {c.counts.pass} / {failures}{c.counts.error > 0 && <> (incl. {c.counts.error} ERROR counted as FAIL)</>} / {c.counts.notApplicable}
                  </Td>
                  <Td>
                    {failures > 0 && (
                      <Button size="sm" variant="outline" onClick={() => onShowFailures(c.checkId)}><ArrowDownToLine className="h-3.5 w-3.5" aria-hidden />Show {failures} failing</Button>
                    )}
                  </Td>
                </tr>
              );
            })}
          </tbody>
        </Table>
      </TableWrap>
    </Card>
  );
}
