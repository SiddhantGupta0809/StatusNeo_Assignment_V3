import { Eye } from 'lucide-react';
import type { CaseResult, CheckResult } from '@/types';
import { Button } from '@/components/ui/Button';
import { Card, CardHeader, CardTitle } from '@/components/ui/Card';
import { Select } from '@/components/ui/Select';
import { Switch } from '@/components/ui/Switch';
import { Table, TableWrap, Td, Th } from '@/components/ui/Table';
import { EmptyState } from '@/components/common/States';
import { VerdictBadge } from '@/components/common/VerdictBadge';
import { formatMs, shortId } from '@/lib/format';

export interface CaseFilters { failuresOnly: boolean; checkId: string }
interface Props {
  cases: CaseResult[];
  checks: CheckResult[];
  filters: CaseFilters;
  onFiltersChange: (f: CaseFilters) => void;
  /** Click 2 of the two-click rule: open the case detail drawer on a specific check. */
  onOpen: (caseId: string, checkId: string) => void;
}

const caseHeadline = (c: CaseResult): string => {
  const t = c.testCase;
  return t.botType === 'rag' ? t.question : t.botType === 'conversational' ? t.title : `${t.expectedLabel}: ${t.documentText.slice(0, 60)}…`;
};

/** Long-format table: one row per (case, check) so every check on every case shows a verdict, reason and evidence pointer. */
export function CaseResultsTable({ cases, checks, filters, onFiltersChange, onOpen }: Props) {
  const rows = cases.flatMap((c) => c.checks.map((ch) => ({ c, ch })))
    .filter(({ ch }) => (filters.checkId === '' || ch.checkId === filters.checkId) && (!filters.failuresOnly || ch.verdict === 'fail' || ch.verdict === 'error'));
  const labelOf = (id: string) => checks.find((x) => x.checkId === id)?.label ?? id;

  return (
    <Card id="case-results">
      <CardHeader>
        <CardTitle>Per-case results</CardTitle>
        <div className="flex flex-wrap items-end gap-4">
          <Switch checked={filters.failuresOnly} onChange={(v) => onFiltersChange({ ...filters, failuresOnly: v })} label="Show failures only (FAIL + ERROR)" />
          <Select label="Check" value={filters.checkId} onChange={(v) => onFiltersChange({ ...filters, checkId: v })} placeholder="All checks" options={checks.map((c) => ({ value: c.checkId, label: c.label }))} className="min-w-[14rem]" />
        </div>
      </CardHeader>
      {rows.length === 0 ? (
        <div className="p-4"><EmptyState title="No matching results" description="Try switching off “Show failures only” or choosing another check." /></div>
      ) : (
        <TableWrap>
          <Table>
            <thead><tr><Th>Case</Th><Th>Check</Th><Th>Verdict</Th><Th>Reason</Th><Th>Evidence</Th><Th>Latency</Th></tr></thead>
            <tbody>
              {rows.map(({ c, ch }) => (
                <tr key={`${c.caseId}-${ch.checkId}`} className={ch.verdict === 'fail' || ch.verdict === 'error' ? 'bg-red-50/40' : undefined}>
                  <Td className="max-w-[16rem]"><span title={c.caseId} className="font-mono text-xs text-muted-foreground">{shortId(c.caseId)}</span><br /><span className="line-clamp-2 text-xs">{caseHeadline(c)}</span></Td>
                  <Td className="whitespace-nowrap font-medium">{labelOf(ch.checkId)}</Td>
                  <Td><VerdictBadge verdict={ch.verdict} explainError /></Td>
                  <Td className="min-w-[16rem] text-xs">{ch.reason}</Td>
                  <Td>
                    <Button size="sm" variant="outline" onClick={() => onOpen(c.caseId, ch.checkId)} aria-label={`View evidence for ${c.caseId}, ${labelOf(ch.checkId)}`}>
                      <Eye className="h-3.5 w-3.5" aria-hidden />View evidence
                    </Button>
                    <p className="mt-1 max-w-[12rem] text-[11px] text-muted-foreground">{ch.evidence.label}</p>
                  </Td>
                  <Td className="whitespace-nowrap text-xs tabular-nums">{formatMs(c.latencyMs)}</Td>
                </tr>
              ))}
            </tbody>
          </Table>
        </TableWrap>
      )}
    </Card>
  );
}
