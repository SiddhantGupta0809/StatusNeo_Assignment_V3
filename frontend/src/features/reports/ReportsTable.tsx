import { Download } from 'lucide-react';
import type { Report } from '@/types';
import { Button } from '@/components/ui/Button';
import { Table, TableWrap, Td, Th } from '@/components/ui/Table';
import { BotTypeTag, ResultBadge } from '@/components/common/StatusBadges';

interface Props { reports: Report[]; downloadingId?: string; onDownload: (r: Report) => void }

/** Two columns as specified: Name, and Result (badge + Download). The bot-type tag is a small aid under the name. */
export function ReportsTable({ reports, downloadingId, onDownload }: Props) {
  return (
    <TableWrap className="rounded-lg border bg-card">
      <Table>
        <thead><tr><Th>Name</Th><Th>Result</Th></tr></thead>
        <tbody>
          {reports.map((r) => (
            <tr key={r.id}>
              <Td><span className="font-mono text-xs sm:text-sm">{r.name}</span> <BotTypeTag botType={r.botType} /></Td>
              <Td>
                <div className="flex flex-wrap items-center gap-3">
                  <ResultBadge result={r.result} />
                  <Button size="sm" variant="outline" loading={downloadingId === r.id} onClick={() => onDownload(r)} aria-label={`Download ${r.name}.xlsx`}><Download className="h-3.5 w-3.5" aria-hidden />Download</Button>
                </div>
              </Td>
            </tr>
          ))}
        </tbody>
      </Table>
    </TableWrap>
  );
}
