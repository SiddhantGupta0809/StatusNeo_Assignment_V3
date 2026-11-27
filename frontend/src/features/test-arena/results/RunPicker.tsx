import { Link } from 'react-router-dom';
import type { RunSummary } from '@/types';
import { Card } from '@/components/ui/Card';
import { Table, TableWrap, Td, Th } from '@/components/ui/Table';
import { BotTypeTag, ResultBadge, outcomeToResult } from '@/components/common/StatusBadges';
import { formatDateTime } from '@/lib/format';

/** Shown when no run is selected: choose a past run to inspect. */
export function RunPicker({ runs }: { runs: RunSummary[] }) {
  return (
    <Card>
      <TableWrap>
        <Table>
          <thead><tr><Th>Run</Th><Th>Bot type</Th><Th>Started</Th><Th>Result</Th></tr></thead>
          <tbody>
            {runs.map((r) => (
              <tr key={r.id}>
                <Td><Link className="font-medium text-primary hover:underline" to={r.id}>{r.name}</Link></Td>
                <Td><BotTypeTag botType={r.botType} /></Td>
                <Td>{formatDateTime(r.startedAt)}</Td>
                <Td><ResultBadge result={outcomeToResult(r.outcome)} /></Td>
              </tr>
            ))}
          </tbody>
        </Table>
      </TableWrap>
    </Card>
  );
}
