import { CheckCircle2, Lock, PencilLine, XCircle } from 'lucide-react';
import type { BotType, ReportResult, RunOutcome, RunStatus, TestSetStatus } from '@/types';
import { Badge } from '@/components/ui/Badge';
import { BOT_TYPE_META } from '@/config/botTypes';

export const BotTypeTag = ({ botType }: { botType: BotType }) => (
  <Badge tone="blue">{BOT_TYPE_META[botType].short}</Badge>
);

export const TestSetStatusBadge = ({ status }: { status: TestSetStatus }) =>
  status === 'published'
    ? <Badge tone="purple"><Lock className="h-3 w-3" aria-hidden />Published (locked)</Badge>
    : <Badge tone="amber"><PencilLine className="h-3 w-3" aria-hidden />Draft</Badge>;

export const ResultBadge = ({ result }: { result: ReportResult }) =>
  result === 'pass'
    ? <Badge tone="green"><CheckCircle2 className="h-3.5 w-3.5" aria-hidden />PASS</Badge>
    : <Badge tone="red"><XCircle className="h-3.5 w-3.5" aria-hidden />FAIL</Badge>;

export const outcomeToResult = (o: RunOutcome): ReportResult => (o === 'certified' ? 'pass' : 'fail');

const STATUS: Record<RunStatus, { tone: 'blue' | 'green' | 'red' | 'amber'; text: string }> = {
  queued: { tone: 'amber', text: 'Queued' }, running: { tone: 'blue', text: 'Running' },
  completed: { tone: 'green', text: 'Completed' }, failed: { tone: 'red', text: 'Failed' },
};
export const RunStatusBadge = ({ status }: { status: RunStatus }) => <Badge tone={STATUS[status].tone}>{STATUS[status].text}</Badge>;
