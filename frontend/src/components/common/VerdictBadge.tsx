import { AlertTriangle, CheckCircle2, MinusCircle, XCircle } from 'lucide-react';
import type { Verdict } from '@/types';
import { Badge, type Tone } from '@/components/ui/Badge';

const META: Record<Verdict, { text: string; tone: Tone; Icon: typeof CheckCircle2 }> = {
  pass: { text: 'PASS', tone: 'green', Icon: CheckCircle2 },
  fail: { text: 'FAIL', tone: 'red', Icon: XCircle },
  not_applicable: { text: 'NOT APPLICABLE', tone: 'grey', Icon: MinusCircle },
  error: { text: 'ERROR', tone: 'amber', Icon: AlertTriangle },
};

/**
 * The single place a verdict is rendered. Colour is never the only signal: every badge has an icon and text.
 * ERROR states that it counts as a fail, so nobody mistakes it for a neutral outcome.
 */
export function VerdictBadge({ verdict, explainError = false }: { verdict: Verdict; explainError?: boolean }) {
  const { text, tone, Icon } = META[verdict];
  return (
    <Badge tone={tone}>
      <Icon className="h-3.5 w-3.5" aria-hidden />
      {text}
      {verdict === 'error' && explainError && <span className="font-normal"> (counts as FAIL)</span>}
    </Badge>
  );
}
