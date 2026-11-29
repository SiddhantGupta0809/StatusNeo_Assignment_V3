import type { Finding } from '@/types';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/Card';
import { VerdictBadge } from '@/components/common/VerdictBadge';

/** One plain-language sentence per check, with its numbers; a failure also says why. */
export function FindingsList({ findings }: { findings: Finding[] }) {
  return (
    <Card>
      <CardHeader><CardTitle>What the audit found</CardTitle></CardHeader>
      <CardContent>
        <ul className="space-y-3">
          {findings.map((f) => (
            <li key={f.checkId} className="flex items-start gap-3 text-sm">
              <span className="mt-0.5 shrink-0"><VerdictBadge verdict={f.status} explainError /></span>
              <span>{f.text}</span>
            </li>
          ))}
        </ul>
      </CardContent>
    </Card>
  );
}
