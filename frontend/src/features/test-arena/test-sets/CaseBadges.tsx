import { Bot, CheckCircle2, Clock, User } from 'lucide-react';
import type { CaseOrigin } from '@/types';
import { Badge } from '@/components/ui/Badge';

export const OriginBadge = ({ origin }: { origin: CaseOrigin }) =>
  origin === 'human'
    ? <Badge tone="blue"><User className="h-3 w-3" aria-hidden />Human-written</Badge>
    : <Badge tone="purple"><Bot className="h-3 w-3" aria-hidden />LLM-generated</Badge>;

export const ReviewBadge = ({ reviewed }: { reviewed: boolean }) =>
  reviewed
    ? <Badge tone="green"><CheckCircle2 className="h-3 w-3" aria-hidden />Reviewed</Badge>
    : <Badge tone="amber"><Clock className="h-3 w-3" aria-hidden />Unreviewed</Badge>;
