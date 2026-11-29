import type { WorstError } from '@/types';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/Card';
import { Table, TableWrap, Td, Th } from '@/components/ui/Table';
import { formatPercent } from '@/lib/format';

/** The most confident mistakes: where the model was sure and wrong. For inspection, not part of the verdict. */
export function WorstErrorsTable({ errors, labels }: { errors: WorstError[]; labels: [string, string] }) {
  return (
    <Card>
      <CardHeader><CardTitle>Most confident mistakes</CardTitle></CardHeader>
      <CardContent>
        <TableWrap>
          <Table aria-label="Most confident mistakes">
            <thead><tr><Th>Row</Th><Th>True label</Th><Th>Predicted</Th><Th>P({labels[1]})</Th><Th>Features</Th></tr></thead>
            <tbody>
              {errors.map((e) => (
                <tr key={e.row}>
                  <Td className="tabular-nums">{e.row}</Td><Td>{labels[e.actual]}</Td><Td>{labels[e.predicted]}</Td><Td className="tabular-nums">{formatPercent(e.probability)}</Td>
                  <Td className="text-xs">{Object.entries(e.features).map(([k, v]) => `${k}=${v ?? 'missing'}`).join(', ')}</Td>
                </tr>
              ))}
            </tbody>
          </Table>
        </TableWrap>
      </CardContent>
    </Card>
  );
}
