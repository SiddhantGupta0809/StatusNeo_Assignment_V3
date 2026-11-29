import { useEffect, useState } from 'react';
import { Info, Wand2 } from 'lucide-react';
import type { Bot, ClassifierPrediction, ClassifierSchema } from '@/types';
import { getClassifierSchema, predictRow } from '@/services';
import { useAsync } from '@/hooks/useAsync';
import { Button } from '@/components/ui/Button';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/Card';
import { Input } from '@/components/ui/Field';
import { Select } from '@/components/ui/Select';
import { ErrorState, LoadingState } from '@/components/common/States';
import { formatMs, formatPercent } from '@/lib/format';
import { EndpointLine } from './EndpointLine';
import { emptyValues, exampleValues, rangeHint, toFeatures, validate, type FormErrors, type FormValues } from './tabularForm';

/** The Playground for a tabular classifier: a form built from the model's own schema, then the predicted label and probability. */
export function TabularPanel({ bot }: { bot: Bot }) {
  const schema = useAsync(() => getClassifierSchema(bot), [bot.id, bot.endpointUrl]);
  return (
    <Card>
      <CardHeader><CardTitle>Predict with {bot.name}</CardTitle></CardHeader>
      <CardContent className="space-y-4">
        <EndpointLine url={bot.endpointUrl} />
        {schema.loading && <LoadingState label="Loading the model's schema" />}
        {schema.error && <ErrorState message={schema.error} onRetry={schema.reload} />}
        {schema.data && <PredictForm bot={bot} schema={schema.data} />}
      </CardContent>
    </Card>
  );
}

function PredictForm({ bot, schema }: { bot: Bot; schema: ClassifierSchema }) {
  const [values, setValues] = useState<FormValues>(() => emptyValues(schema));
  const [errors, setErrors] = useState<FormErrors>({});
  const [busy, setBusy] = useState(false);
  const [apiError, setApiError] = useState<string>();
  const [result, setResult] = useState<ClassifierPrediction>();
  useEffect(() => { setValues(emptyValues(schema)); setErrors({}); setResult(undefined); setApiError(undefined); }, [schema]);

  const set = (name: string, value: string) => { setValues((v) => ({ ...v, [name]: value })); setErrors((e) => { const { [name]: _drop, ...rest } = e; return rest; }); };
  const useExample = () => { setValues(exampleValues(schema)); setErrors({}); setApiError(undefined); };
  const predict = async () => {
    const found = validate(schema, values);
    setErrors(found); setApiError(undefined);
    if (Object.keys(found).length) return;
    setBusy(true);
    try { setResult(await predictRow(bot, toFeatures(schema, values))); }
    catch (e) { setResult(undefined); setApiError(e instanceof Error ? e.message : 'The prediction failed.'); }
    finally { setBusy(false); }
  };

  return (
    <div className="space-y-4">
      <p role="note" className="flex items-start gap-2 rounded-md border border-blue-200 bg-blue-50 p-3 text-sm text-blue-950">
        <Info className="mt-0.5 h-4 w-4 shrink-0" aria-hidden />
        <span>
          {schema.sensitiveAttributes.length > 0 && (
            <>
              {schema.sensitiveAttributes.map((a, i) => <span key={a}>{i > 0 && ' and '}<code>{a}</code></span>)} {schema.sensitiveAttributes.length > 1 ? 'are' : 'is'}{' '}
              <strong>not {schema.sensitiveAttributes.length > 1 ? 'inputs' : 'an input'}</strong> of this model: used only by the audit, to compare outcomes between groups.{' '}
            </>
          )}
          Positive label: <strong>{schema.positiveLabel}</strong>. Decision threshold: <strong>{schema.threshold}</strong>.
        </span>
      </p>

      <form onSubmit={(e) => { e.preventDefault(); void predict(); }} noValidate className="space-y-4">
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {schema.features.map((f) => (
            <div key={f.name}>
              {f.type === 'categorical'
                ? <Select label={f.name} value={values[f.name] ?? ''} onChange={(v) => set(f.name, v)} placeholder={f.nullable ? 'Not given' : 'Select…'} options={f.categories.map((c) => ({ value: c, label: c }))} aria-invalid={Boolean(errors[f.name])} />
                : <Input label={f.name} type="text" inputMode="decimal" value={values[f.name] ?? ''} onChange={(e) => set(f.name, e.target.value)} aria-invalid={Boolean(errors[f.name])} />}
              {errors[f.name]
                ? <p role="alert" className="mt-1 text-xs text-red-800">{errors[f.name]}</p>
                : <p className="mt-1 text-xs text-muted-foreground">{rangeHint(f)}</p>}
            </div>
          ))}
        </div>
        <div className="flex flex-wrap items-center gap-3">
          <Button type="button" variant="outline" onClick={useExample}><Wand2 className="h-4 w-4" aria-hidden />Use an example row</Button>
          <Button type="submit" loading={busy} className="ml-auto">Predict</Button>
        </div>
      </form>

      {apiError && <p role="alert" className="rounded-md border border-red-300 bg-red-50 p-3 text-sm text-red-900">{apiError}</p>}
      {result && <Prediction result={result} positive={schema.positiveLabel} />}

      <details className="rounded-md border bg-background p-3 text-sm">
        <summary className="cursor-pointer font-semibold">Model card</summary>
        <p className="mt-2">{schema.modelCard}</p>
        <p className="mt-2 text-xs text-muted-foreground">Data: {schema.licence}. Model version {schema.modelVersion}; scikit-learn {schema.versions['scikit-learn'] ?? '?'}.</p>
      </details>
    </div>
  );
}

function Prediction({ result, positive }: { result: ClassifierPrediction; positive: string }) {
  return (
    <section aria-label="Prediction" className="rounded-md border bg-background p-4">
      <p className="text-xs font-semibold text-muted-foreground">Predicted label</p>
      <p className="text-2xl font-bold">{result.label}</p>
      <p className="mt-3 text-xs font-semibold text-muted-foreground">Probability of {positive}</p>
      <div className="mt-1 flex items-center gap-3 text-sm">
        <span role="img" aria-label={`${formatPercent(result.probability)} probability of ${positive}`} className="h-3 flex-1 overflow-hidden rounded-full bg-muted">
          <span className="block h-full bg-primary" style={{ width: `${result.probability * 100}%` }} />
        </span>
        <strong className="w-16 text-right tabular-nums">{formatPercent(result.probability)}</strong>
      </div>
      <ul className="mt-3 space-y-1 text-sm">
        {Object.entries(result.probabilities).map(([label, p]) => <li key={label} className="flex justify-between gap-4"><span>{label}</span><span className="tabular-nums">{formatPercent(p)}</span></li>)}
      </ul>
      <p className="mt-3 text-xs text-muted-foreground">Response time: {formatMs(result.latencyMs)} · model {result.modelVersion}</p>
    </section>
  );
}
