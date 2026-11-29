import type { RunReport } from '@/types';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/Card';
import { shortHash } from '@/lib/format';

const Row = ({ label, children }: { label: string; children: React.ReactNode }) => (
  <div><dt className="text-xs font-semibold text-muted-foreground">{label}</dt><dd className="break-words text-sm">{children}</dd></div>
);

/** What exactly was audited and how: model, datasets with checksums, settings and library versions (so a result can be reproduced). */
export function ModelDetails({ report }: { report: RunReport }) {
  const { model, datasets, settings } = report;
  return (
    <Card>
      <CardHeader><CardTitle>Model, datasets and settings</CardTitle></CardHeader>
      <CardContent>
        <dl className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          <Row label="Model">{model?.displayName ?? model?.slug ?? 'Not published by the bot'}</Row>
          <Row label="Version served">{model?.servedVersion || model?.modelVersion || '—'}</Row>
          <Row label="Trained at">{model?.trainedAt ?? '—'}</Row>
          <Row label="Scoring dataset">{datasets.scoring.name} · {datasets.scoring.rows.toLocaleString('en-IN')} rows · <code title={datasets.scoring.sha256}>{shortHash(datasets.scoring.sha256)}</code></Row>
          <Row label="Current dataset">{datasets.current.name} · {datasets.current.rows.toLocaleString('en-IN')} rows · <code title={datasets.current.sha256}>{shortHash(datasets.current.sha256)}</code></Row>
          <Row label="Declared sensitive attributes">{settings.sensitiveAttributes.length ? settings.sensitiveAttributes.join(', ') : 'none (fairness not applicable)'}</Row>
          <Row label="Decision threshold">{settings.threshold ?? 'not published'} (positive label {settings.positiveLabel})</Row>
          <Row label="Bootstrap">{settings.bootstrapResamples.toLocaleString('en-IN')} resamples, seed {settings.seed}, 95% percentile interval</Row>
          <Row label="Smallest group assessed">{settings.minGroupRows} rows and {settings.minGroupPositives} true positives</Row>
          <Row label="Libraries">{model?.versions ? Object.entries(model.versions).map(([k, v]) => `${k} ${v}`).join(', ') : '—'}</Row>
          <Row label="Inputs sent to the model">{settings.features.join(', ')}</Row>
          <Row label="Data licence">{model?.licence ?? '—'}</Row>
        </dl>
        {model?.modelCard && <p className="mt-4 rounded-md border bg-background p-3 text-sm">{model.modelCard}</p>}
        {report.notes && <p className="mt-3 text-sm"><strong>Notes:</strong> {report.notes}</p>}
      </CardContent>
    </Card>
  );
}
