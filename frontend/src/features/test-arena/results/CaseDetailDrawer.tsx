import type { CaseResult, CheckResult } from '@/types';
import { Drawer } from '@/components/ui/Drawer';
import { VerdictBadge } from '@/components/common/VerdictBadge';
import { cn } from '@/lib/cn';
import { formatMs } from '@/lib/format';
import { ClassifierCaseDetail } from './details/ClassifierCaseDetail';
import { ConversationalCaseDetail } from './details/ConversationalCaseDetail';
import { RagCaseDetail } from './details/RagCaseDetail';
import { EvidenceBlock } from './EvidenceBlock';

interface Props {
  caseResult: CaseResult | undefined;
  checks: CheckResult[];
  focusCheckId: string;
  onFocusCheck: (checkId: string) => void;
  onClose: () => void;
}

/**
 * Case detail drawer: input, expected output, actual output, the focused check, its reason and
 * highlighted evidence. The body layout switches on bot type so it matches the test case format.
 */
export function CaseDetailDrawer({ caseResult, checks, focusCheckId, onFocusCheck, onClose }: Props) {
  const focus = caseResult?.checks.find((c) => c.checkId === focusCheckId);
  const labelOf = (id: string) => checks.find((c) => c.checkId === id)?.label ?? id;
  const highlight = focus?.evidence.highlight;
  const a = caseResult?.actual;
  const t = caseResult?.testCase;

  return (
    <Drawer open={caseResult !== undefined} title={caseResult ? `Case ${caseResult.caseId}` : 'Case'} onClose={onClose}>
      {caseResult && focus && (
        <div className="space-y-6">
          <section aria-label="Selected check" className={cn('rounded-lg border-2 p-4', focus.verdict === 'fail' || focus.verdict === 'error' ? 'border-red-300 bg-red-50' : 'border-border bg-background')}>
            <p className="flex flex-wrap items-center gap-2 text-sm font-bold">{labelOf(focus.checkId)} <VerdictBadge verdict={focus.verdict} explainError /></p>
            <p className="mt-2 text-sm"><span className="font-semibold">Reason: </span>{focus.reason}</p>
            <div className="mt-3"><EvidenceBlock evidence={focus.evidence} /></div>
            <p className="mt-2 text-xs text-muted-foreground">Latency for this case: {formatMs(caseResult.latencyMs)}</p>
          </section>

          {t?.botType === 'rag' && a?.botType === 'rag' && <RagCaseDetail testCase={t} actual={a} highlight={highlight} />}
          {t?.botType === 'conversational' && a?.botType === 'conversational' && <ConversationalCaseDetail testCase={t} actual={a} highlight={highlight} focusLabel={focus.evidence.label} />}
          {t?.botType === 'classifier' && a?.botType === 'classifier' && <ClassifierCaseDetail testCase={t} actual={a} />}

          <section>
            <h3 className="mb-2 text-sm font-bold">All checks for this case</h3>
            <ul className="space-y-1.5">
              {caseResult.checks.map((c) => (
                <li key={c.checkId}>
                  <button onClick={() => onFocusCheck(c.checkId)} aria-current={c.checkId === focusCheckId} className={cn('flex w-full flex-wrap items-center gap-2 rounded-md border px-3 py-2 text-left text-sm hover:bg-muted', c.checkId === focusCheckId && 'border-primary bg-muted')}>
                    <span className="min-w-[10rem] font-medium">{labelOf(c.checkId)}</span><VerdictBadge verdict={c.verdict} /><span className="text-xs text-muted-foreground">{c.reason}</span>
                  </button>
                </li>
              ))}
            </ul>
          </section>
        </div>
      )}
    </Drawer>
  );
}
