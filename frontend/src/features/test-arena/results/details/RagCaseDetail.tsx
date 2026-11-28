import type { CitedSource, RagActual, RagTestCase } from '@/types';
import { formatPages } from '@/lib/retrieval';
import { HighlightedText } from '@/components/common/HighlightedText';
import { Pair, Section } from './Pair';

const refs = (r: { document: string; page: number }[], none = 'None (out of scope)') => (r.length ? r.map((x) => `${x.document}, page ${x.page}`).join('\n') : none);
const cited = (r: CitedSource[]) => (r.length ? r.map((x) => [`${x.document}, page ${x.page}`, x.policyId, x.section].filter(Boolean).join(' · ')).join('\n') : 'No citations returned');

/** Mirrors the RAG test case format: question, expected answer, expected source(s). */
export function RagCaseDetail({ testCase, actual, highlight }: { testCase: RagTestCase; actual: RagActual; highlight?: string }) {
  return (
    <div className="space-y-4">
      {actual.error && <p role="alert" className="rounded-md border border-red-300 bg-red-50 p-3 text-sm text-red-900">The bot could not be called: {actual.error}</p>}
      <Section title="Input: question"><p className="rounded-md border bg-card p-3 text-sm">{testCase.question}</p></Section>
      <Section title="Answer">
        <Pair expected={testCase.expectedAnswer} actual={actual.error ? '(no answer: the bot call failed)' : <HighlightedText text={actual.answer} highlight={highlight} />} />
        {actual.refused && <p className="text-xs text-muted-foreground">The bot refused to answer this question.</p>}
      </Section>
      <Section title="Sources">
        <Pair expectedTitle="Expected source(s)" actualTitle="Cited by the bot" expected={refs(testCase.expectedSources)} actual={<HighlightedText text={cited(actual.citations)} highlight={highlight} />} />
      </Section>
      {testCase.expectedContext && (
        <Section title="Expected source passage">
          <p className="whitespace-pre-wrap rounded-md border bg-card p-3 text-xs">{testCase.expectedContext}</p>
        </Section>
      )}
      {actual.retrieval && actual.retrieval.items.length > 0 && (
        <Section title={`Retrieval ranking (top ${actual.retrieval.k} are scored; ${actual.retrieval.items.length} retrieved)`}>
          <ol className="space-y-1 text-xs">
            {actual.retrieval.items.map((it) => (
              <li key={it.rank} className={`flex flex-wrap items-center gap-x-2 rounded-md border px-2 py-1.5 ${it.rank > actual.retrieval!.k ? 'bg-muted/50 text-muted-foreground' : 'bg-card'}`}>
                <span className="font-mono font-semibold">#{it.rank}</span>
                {it.relevant === true && <span className="rounded bg-green-100 px-1.5 text-[10px] font-semibold text-green-900">Relevant</span>}
                {it.relevant === false && <span className="rounded bg-slate-100 px-1.5 text-[10px] font-semibold text-slate-700">Not relevant</span>}
                {it.sentToModel && <span className="rounded bg-blue-100 px-1.5 text-[10px] font-semibold text-blue-900">Sent to the model</span>}
                <span>{formatPages({ page: it.page, pageEnd: it.pageEnd })}</span>
                <span>similarity {it.similarity === null ? '?' : it.similarity.toFixed(2)}</span>
                {it.sectionPath && <span>{it.sectionPath}</span>}
              </li>
            ))}
          </ol>
        </Section>
      )}
      <Section title="Context the bot sent to its language model">
        {actual.retrievedChunks.length === 0 && <p className="text-sm text-muted-foreground">No context was used{actual.refused ? ' (the bot refused)' : ''}.</p>}
        <ul className="space-y-2">
          {actual.retrievedChunks.map((c, i) => (
            <li key={i} className="rounded-md border bg-card p-3 text-xs"><p className="font-semibold">{c.document}, page {c.page}</p><p className="mt-1"><HighlightedText text={c.text} highlight={highlight} /></p></li>
          ))}
        </ul>
      </Section>
    </div>
  );
}
