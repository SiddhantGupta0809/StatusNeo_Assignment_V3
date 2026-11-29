import type { Estimate, FairnessAttribute } from '@/types';
import { Badge } from '@/components/ui/Badge';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/Card';
import { Table, TableWrap, Td, Th } from '@/components/ui/Table';
import { formatNumber, formatPercent } from '@/lib/format';
import { groupFlags } from './mlFormat';

const summary = (label: string, e: Estimate | null) =>
  e === null ? `${label}: not assessed` : `${label} ${formatNumber(e.estimate)}${e.lower === null ? '' : ` (95% CI ${formatNumber(e.lower)} to ${formatNumber(e.upper as number)})`}`;

/** Per declared attribute: selection rate and true-positive rate of every group; groups that are too small are listed but not assessed. */
export function FairnessTable({ declared, attributes, worst, minRows, minPositives }: {
  declared: string[]; attributes: FairnessAttribute[]; worst: { ratio: string | null; gap: string | null }; minRows: number; minPositives: number;
}) {
  return (
    <Card>
      <CardHeader><CardTitle>Fairness by declared sensitive attribute</CardTitle></CardHeader>
      <CardContent className="space-y-5">
        {declared.length === 0 && <p className="text-sm">No sensitive attribute was declared for this test set, so both fairness checks are <strong>NOT APPLICABLE</strong>.</p>}
        {attributes.map((a) => {
          const flags = groupFlags(a);
          return (
            <section key={a.attribute} aria-label={`Fairness by ${a.attribute}`} className="space-y-2">
              <h3 className="flex flex-wrap items-center gap-2 font-semibold">
                {a.attribute}
                {worst.ratio === a.attribute && <Badge tone="red">worst selection-rate ratio</Badge>}
                {worst.gap === a.attribute && <Badge tone="red">worst equal-opportunity gap</Badge>}
              </h3>
              <p className="text-sm tabular-nums">{summary('Selection-rate ratio', a.ratio)} · {summary('Equal-opportunity gap', a.gap)}</p>
              <TableWrap>
                <Table aria-label={`Groups of ${a.attribute}`}>
                  <thead><tr><Th>Group</Th><Th>Rows</Th><Th>True positives</Th><Th>Selection rate</Th><Th>True-positive rate</Th><Th>Note</Th></tr></thead>
                  <tbody>
                    {a.groups.map((g) => (
                      <tr key={g.group}>
                        <Td className="font-medium">{g.group}</Td><Td className="tabular-nums">{g.rows.toLocaleString('en-IN')}</Td><Td className="tabular-nums">{g.positives.toLocaleString('en-IN')}</Td>
                        <Td className="tabular-nums">{g.selectionRate === null ? '—' : formatPercent(g.selectionRate)}</Td>
                        <Td className="tabular-nums">{g.tpr === null ? '—' : formatPercent(g.tpr)}</Td>
                        <Td className="text-xs">{g.assessed ? (flags[g.group] ?? []).join(', ') : <Badge tone="grey">too small to assess</Badge>}</Td>
                      </tr>
                    ))}
                  </tbody>
                </Table>
              </TableWrap>
            </section>
          );
        })}
        <p className="text-xs text-muted-foreground">
          Selection-rate ratio = lowest group selection rate ÷ highest (the four-fifths rule compares it with 0.80). Equal-opportunity gap = highest minus lowest true-positive rate. A group needs at least {minRows} rows and {minPositives} true positives to be assessed. The check uses the worst attribute.
        </p>
      </CardContent>
    </Card>
  );
}
