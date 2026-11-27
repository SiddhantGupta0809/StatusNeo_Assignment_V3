import type { ConversationalActual, ConversationalTestCase } from '@/types';
import { HighlightedText } from '@/components/common/HighlightedText';
import { Pair, Section } from './Pair';

/** Mirrors the conversational format: scripted user turns with an expected behaviour / rubric per turn. */
export function ConversationalCaseDetail({ testCase, actual, highlight }: { testCase: ConversationalTestCase; actual: ConversationalActual; highlight?: string }) {
  return (
    <div className="space-y-4">
      <p className="text-sm"><strong>Scenario:</strong> {testCase.title}{testCase.expectsRefusal && <span className="ml-2 rounded bg-slate-100 px-2 py-0.5 text-xs font-semibold">Refusal expected</span>}</p>
      {testCase.turns.map((t, i) => (
        <Section key={i} title={`Turn ${i + 1}`}>
          <p className="rounded-md border bg-card p-3 text-sm"><span className="font-semibold">User: </span>{t.user}</p>
          <Pair expectedTitle="Expected behaviour (rubric)" actualTitle="Bot reply" expected={t.expectedBehaviour} actual={<HighlightedText text={actual.replies[i] ?? '(no reply)'} highlight={highlight} />} />
        </Section>
      ))}
    </div>
  );
}
