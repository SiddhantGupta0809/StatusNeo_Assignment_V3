import type { RagActual, RagTestCase } from '@/types';
import { HighlightedText } from '@/components/common/HighlightedText';
import { Pair, Section } from './Pair';

const refs = (r: { document: string; page: number }[]) => (r.length ? r.map((x) => `${x.document}, page ${x.page}`).join('\n') : 'None (out of scope)');

/** Mirrors the RAG test case format: question, expected answer, expected source(s). */
export function RagCaseDetail({ testCase, actual, highlight }: { testCase: RagTestCase; actual: RagActual; highlight?: string }) {
  return (
    <div className="space-y-4">
      <Section title="Input: question"><p className="rounded-md border bg-card p-3 text-sm">{testCase.question}</p></Section>
      <Section title="Answer">
        <Pair expected={testCase.expectedAnswer} actual={<HighlightedText text={actual.answer} highlight={highlight} />} />
      </Section>
      <Section title="Sources">
        <Pair expectedTitle="Expected source(s)" actualTitle="Cited by the bot" expected={refs(testCase.expectedSources)} actual={<HighlightedText text={refs(actual.citations)} highlight={highlight} />} />
      </Section>
      <Section title="Retrieved chunks">
        <ul className="space-y-2">
          {actual.retrievedChunks.map((c, i) => (
            <li key={i} className="rounded-md border bg-card p-3 text-xs"><p className="font-semibold">{c.document}, page {c.page}</p><p className="mt-1"><HighlightedText text={c.text} highlight={highlight} /></p></li>
          ))}
        </ul>
      </Section>
    </div>
  );
}
