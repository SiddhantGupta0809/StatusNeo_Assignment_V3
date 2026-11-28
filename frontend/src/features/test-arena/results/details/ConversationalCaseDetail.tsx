import type { ConversationalActual, ConversationalTestCase, ConversationTurnResult } from '@/types';
import { HighlightedText } from '@/components/common/HighlightedText';
import { CitationList } from '@/features/playground/CitationList';
import { cn } from '@/lib/cn';
import { formatMs } from '@/lib/format';
import { Pair, Section } from './Pair';

const turnOf = (label: string | undefined): number | undefined => {
  const m = label?.match(/^Turn (\d+)/);
  return m ? Number(m[1]) : undefined;
};

function TurnFacts({ turn }: { turn: ConversationTurnResult }) {
  const tag = 'rounded px-2 py-0.5 text-xs font-semibold';
  return (
    <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
      {turn.refused === null ? <span className={cn(tag, 'bg-slate-100 text-slate-800')}>Refusal unknown</span>
        : turn.refused ? <span className={cn(tag, 'bg-amber-100 text-amber-900')}>Refused</span>
        : <span className={cn(tag, 'bg-green-100 text-green-900')}>Answered</span>}
      {turn.intent && <span>Intent: {turn.intent}</span>}
      <span>Latency: {formatMs(turn.latencyMs)}</span>
      {turn.truncated && <span className="text-amber-900">User message was cut to the bot's limit</span>}
    </div>
  );
}

/**
 * The conversation turn by turn: what the customer said, the rubric, the bot's actual reply, whether it refused,
 * the sources it cited, and the latency. The turn named by the focused check is outlined.
 */
export function ConversationalCaseDetail({ testCase, actual, highlight, focusLabel }: { testCase: ConversationalTestCase; actual: ConversationalActual; highlight?: string; focusLabel?: string }) {
  const focus = turnOf(focusLabel);
  return (
    <div className="space-y-4">
      <p className="text-sm"><strong>Scenario:</strong> {testCase.title}{testCase.expectsRefusal && <span className="ml-2 rounded bg-slate-100 px-2 py-0.5 text-xs font-semibold">Refusal expected</span>}</p>
      {actual.error && <p role="alert" className="rounded-md border border-red-300 bg-red-50 p-3 text-sm text-red-900">The conversation could not be completed: {actual.error}</p>}
      {testCase.turns.map((t, i) => {
        const turn = actual.turns?.[i];
        const played = turn !== undefined || actual.replies[i] !== undefined;
        return (
          <Section key={i} title={`Turn ${i + 1}`}>
            <div className={cn('space-y-2 rounded-md', focus === i + 1 && 'ring-2 ring-primary ring-offset-2')}>
              <p className="rounded-md border bg-card p-3 text-sm"><span className="font-semibold">User: </span>{t.user}</p>
              {!played
                ? <p className="rounded-md border border-dashed p-3 text-sm text-muted-foreground">Not played: an earlier turn failed.</p>
                : turn?.error
                  ? <p role="alert" className="rounded-md border border-red-300 bg-red-50 p-3 text-sm text-red-900">This turn failed: {turn.error}</p>
                  : <Pair expectedTitle="Expected behaviour (rubric)" actualTitle="Bot reply" expected={t.expectedBehaviour}
                      actual={<HighlightedText text={turn?.reply ?? actual.replies[i] ?? '(no reply)'} highlight={highlight} />} />}
              {turn && !turn.error && <TurnFacts turn={turn} />}
              {turn?.citations && turn.citations.length > 0 && <CitationList citations={turn.citations.map((c) => ({ document: c.document, page: c.page ?? 0, url: c.url ?? null, sourceType: c.sourceType }))} />}
              {turn?.citations && turn.citations.length === 0 && !turn.refused && !turn.error && <p className="text-xs text-amber-900">No source was cited for this answer.</p>}
            </div>
          </Section>
        );
      })}
      {testCase.expectedContext && (
        <Section title="Source text this scenario was written from"><p className="whitespace-pre-wrap rounded-md border bg-card p-3 text-xs">{testCase.expectedContext}</p></Section>
      )}
    </div>
  );
}
