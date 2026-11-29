import type { ClassifierTestCase } from '@/types';
import { getDatasets } from '@/services';
import { useAsync } from '@/hooks/useAsync';
import { Select } from '@/components/ui/Select';
import { Textarea } from '@/components/ui/Field';
import { ErrorState, LoadingState } from '@/components/common/States';
import { shortHash } from '@/lib/format';
import { changedDatasets, chooseDataset, toggleAttribute } from './datasetCase';
import type { EditorProps } from './types';

/** The classifier case: which labelled dataset to score, which current batch to compare for drift, which sensitive attributes to audit. */
export function DatasetCaseEditor({ value, onChange, readOnly }: EditorProps<ClassifierTestCase>) {
  const datasets = useAsync(() => getDatasets(), []);
  if (datasets.loading) return <LoadingState label="Loading datasets" />;
  if (datasets.error || !datasets.data) return <ErrorState message={datasets.error ?? 'Datasets are not available.'} onRetry={datasets.reload} />;

  const all = datasets.data;
  const scoringSets = all.filter((d) => d.role === 'scoring');
  const currentSets = all.filter((d) => d.role === 'current');
  const scoring = all.find((d) => d.name === value.scoringDataset);
  const current = all.find((d) => d.name === value.currentDataset);
  const changed = changedDatasets(value, all);
  const describe = (d: typeof scoring) => d && (
    <p className="mt-1 text-xs text-muted-foreground">{d.rows.toLocaleString('en-IN')} rows · <code title={d.sha256}>{shortHash(d.sha256)}</code> · {d.description}</p>
  );

  return (
    <div className="space-y-4">
      {changed.length > 0 && (
        <p role="alert" className="rounded-md border border-amber-300 bg-amber-50 p-3 text-sm text-amber-950">
          {changed.join(', ')} {changed.length === 1 ? 'has' : 'have'} changed since you chose {changed.length === 1 ? 'it' : 'them'}. Choose again so the set records the current checksum; a run refuses a changed dataset.
        </p>
      )}
      <div className="grid gap-4 md:grid-cols-2">
        <div>
          <Select label="Scoring dataset (labelled)" value={value.scoringDataset} disabled={readOnly} placeholder="Choose a dataset"
            onChange={(name) => onChange(chooseDataset(value, 'scoring', scoringSets.find((d) => d.name === name)))}
            options={scoringSets.map((d) => ({ value: d.name, label: d.name }))} hint="Rows with the true label: used for AUC, F1, accuracy, calibration and fairness." />
          {describe(scoring)}
        </div>
        <div>
          <Select label="Current dataset (for drift)" value={value.currentDataset} disabled={readOnly} placeholder="Choose a dataset"
            onChange={(name) => onChange(chooseDataset(value, 'current', currentSets.find((d) => d.name === name)))}
            options={currentSets.map((d) => ({ value: d.name, label: d.name }))} hint="A recent batch of inputs compared with the training data (stable or shifted)." />
          {describe(current)}
        </div>
      </div>

      <fieldset disabled={readOnly || !scoring} className="rounded-md border p-3">
        <legend className="px-1 text-xs font-semibold text-muted-foreground">Sensitive attributes to audit</legend>
        {!scoring && <p className="text-sm text-muted-foreground">Choose a scoring dataset to see the attributes it declares.</p>}
        {scoring && scoring.sensitiveAttributes.length === 0 && <p className="text-sm text-muted-foreground">This dataset declares no sensitive attribute.</p>}
        <div className="flex flex-wrap gap-4">
          {scoring?.sensitiveAttributes.map((a) => (
            <label key={a} className="flex items-center gap-2 text-sm">
              <input type="checkbox" checked={value.sensitiveAttributes.includes(a)} onChange={() => onChange(toggleAttribute(value, a, scoring))} />{a}
            </label>
          ))}
        </div>
        {scoring && value.sensitiveAttributes.length === 0 && (
          <p className="mt-2 text-xs text-amber-900">None ticked: both fairness checks will be NOT APPLICABLE (they are never shown as 0).</p>
        )}
      </fieldset>

      <Textarea label="Notes (optional)" rows={2} value={value.notes ?? ''} disabled={readOnly} onChange={(e) => onChange({ ...value, notes: e.target.value })} />
    </div>
  );
}
