import { Link } from 'react-router-dom';
import type { RunSummary } from '@/types';
import { Card } from '@/components/ui/Card';
import { Table, TableWrap, Td, Th } from '@/components/ui/Table';
import { BotTypeTag, ResultBadge, RunStatusBadge, outcomeToResult } from '@/components/common/StatusBadges';
import { formatDateTime } from '@/lib/format';

/** Shown when no run is selected: choose a past run to inspect. */
export function RunPicker({ runs }: { runs: RunSummary[] }) {
  return (
    <Card>
      <TableWrap>
        <Table>
          <thead><tr><Th>Run</Th><Th>Bot type</Th><Th>Started</Th><Th>Status</Th><Th>Result</Th></tr></thead>
          <tbody>
            {runs.map((r) => (
              <tr key={r.id}>
                <Td><Link className="font-medium text-primary hover:underline" to={r.id}>{r.name}</Link></Td>
                <Td><BotTypeTag botType={r.botType} /></Td>
                <Td>{formatDateTime(r.startedAt)}</Td>
                <Td><RunStatusBadge status={r.status} /></Td>
                <Td>{r.status === 'completed' && r.outcome ? <ResultBadge result={outcomeToResult(r.outcome)} /> : <span className="text-muted-foreground">—</span>}</Td>
              </tr>
            ))}
          </tbody>
        </Table>
      </TableWrap>
    </Card>
  );
}
