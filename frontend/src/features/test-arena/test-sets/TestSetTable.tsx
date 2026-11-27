import { Link } from 'react-router-dom';
import { Copy, GitBranch } from 'lucide-react';
import type { TestSetSummary } from '@/types';
import { BotTypeTag, TestSetStatusBadge } from '@/components/common/StatusBadges';
import { Button } from '@/components/ui/Button';
import { Table, TableWrap, Td, Th } from '@/components/ui/Table';
import { shortHash } from '@/lib/format';

interface Props {
  testSets: TestSetSummary[];
  busyId?: string;
  onCreateVersion: (id: string) => void;
}

export function TestSetTable({ testSets, busyId, onCreateVersion }: Props) {
  return (
    <TableWrap className="rounded-lg border bg-card">
      <Table>
        <thead>
          <tr><Th>Name</Th><Th>Bot type</Th><Th>Version</Th><Th>Status</Th><Th>Checksum (SHA-256)</Th><Th>Cases</Th><Th>Review progress</Th><Th>Actions</Th></tr>
        </thead>
        <tbody>
          {testSets.map((t) => {
            const done = t.reviewedCount === t.caseCount;
            return (
              <tr key={t.id}>
                <Td><Link className="font-medium text-primary underline-offset-2 hover:underline" to={t.id}>{t.name}</Link></Td>
                <Td><BotTypeTag botType={t.botType} /></Td>
                <Td>v{t.version}</Td>
                <Td><TestSetStatusBadge status={t.status} /></Td>
                <Td><code title={t.checksum} className="inline-flex items-center gap-1 text-xs"><Copy className="h-3 w-3" aria-hidden />{shortHash(t.checksum)}</code></Td>
                <Td>{t.caseCount}</Td>
                <Td><span className={done ? '' : 'font-semibold text-amber-900'}>{t.reviewedCount}/{t.caseCount} reviewed</span></Td>
                <Td>
                  {t.status === 'published'
                    ? <Button size="sm" variant="outline" loading={busyId === t.id} onClick={() => onCreateVersion(t.id)}><GitBranch className="h-3.5 w-3.5" aria-hidden />Create new version</Button>
                    : <Link to={t.id} className="text-sm font-medium text-primary hover:underline">Review &amp; edit</Link>}
                </Td>
              </tr>
            );
          })}
        </tbody>
      </Table>
    </TableWrap>
  );
}
