import type { ClassifierActual, ClassifierTestCase } from '@/types';
import { formatPercent } from '@/lib/format';
import { Pair, Section } from './Pair';

/** Mirrors the classifier format: document text (or file) and the expected label. */
export function ClassifierCaseDetail({ testCase, actual }: { testCase: ClassifierTestCase; actual: ClassifierActual }) {
  return (
    <div className="space-y-4">
      <Section title={`Input: document${testCase.fileName ? ` (${testCase.fileName})` : ''}`}>
        <p className="rounded-md border bg-card p-3 text-sm">{testCase.documentText}</p>
      </Section>
      <Section title="Label">
        <Pair
          expectedTitle="Expected label" actualTitle="Predicted label"
          expected={<strong>{testCase.expectedLabel}</strong>}
          actual={actual.predictedLabel === null ? <span className="font-semibold text-amber-900">No label (model error)</span> : <><strong>{actual.predictedLabel}</strong> · confidence {formatPercent(actual.confidence ?? 0)}</>}
        />
      </Section>
      {actual.top3.length > 0 && (
        <Section title="Top 3 labels">
          <ol className="list-decimal pl-5 text-sm">{actual.top3.map((t) => <li key={t.label}>{t.label}: {formatPercent(t.score)}</li>)}</ol>
        </Section>
      )}
    </div>
  );
}
