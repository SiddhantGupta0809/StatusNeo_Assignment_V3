import { useState, type ChangeEvent } from 'react';
import { Trash2, Upload } from 'lucide-react';
import type { Bot, ClassifierPrediction } from '@/types';
import { classifyDocument } from '@/services';
import { Button } from '@/components/ui/Button';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/Card';
import { Textarea } from '@/components/ui/Field';
import { formatMs, formatPercent } from '@/lib/format';
import { EndpointLine } from './EndpointLine';

/** Text area or file upload instead of a chat window. Shows predicted label, confidence and top-3. */
export function ClassifierPanel({ bot }: { bot: Bot }) {
  const [text, setText] = useState('');
  const [fileName, setFileName] = useState<string>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();
  const [result, setResult] = useState<ClassifierPrediction>();

  const onFile = async (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setFileName(file.name);
    if (file.type.startsWith('text/')) setText(await file.text());
  };
  const clear = () => { setText(''); setFileName(undefined); setResult(undefined); setError(undefined); };
  const run = async () => {
    setBusy(true); setError(undefined);
    try { setResult(await classifyDocument(bot.id, { text, fileName })); }
    catch (e) { setError(e instanceof Error ? e.message : 'Classification failed.'); }
    finally { setBusy(false); }
  };

  return (
    <Card>
      <CardHeader>
        <CardTitle>Classify a document with {bot.name}</CardTitle>
        <Button variant="outline" size="sm" onClick={clear}><Trash2 className="h-4 w-4" aria-hidden />Clear conversation</Button>
      </CardHeader>
      <CardContent className="space-y-4">
        <EndpointLine url={bot.endpointUrl} />
        <Textarea label="Document text" rows={7} value={text} onChange={(e) => setText(e.target.value)} placeholder="Paste document text here, e.g. INVOICE #1042. Amount due: INR 48,500…" />
        <div className="flex flex-wrap items-center gap-3">
          <label className="inline-flex cursor-pointer items-center gap-2 rounded-md border bg-card px-3 py-2 text-sm font-medium hover:bg-muted focus-within:ring-2 focus-within:ring-ring">
            <Upload className="h-4 w-4" aria-hidden />Upload file
            <input type="file" className="sr-only" onChange={onFile} />
          </label>
          {fileName && <span className="text-sm text-muted-foreground">Selected: {fileName}</span>}
          <Button onClick={run} loading={busy} disabled={!text.trim() && !fileName} className="ml-auto">Classify</Button>
        </div>
        {error && <p role="alert" className="text-sm text-red-800">{error}</p>}
        {result && (
          <section aria-label="Prediction" className="rounded-md border bg-background p-4">
            <p className="text-xs font-semibold text-muted-foreground">Predicted label</p>
            <p className="text-2xl font-bold">{result.label}</p>
            <p className="text-sm">Confidence: <strong>{formatPercent(result.confidence)}</strong></p>
            <p className="mt-3 text-xs font-semibold text-muted-foreground">Top 3 labels</p>
            <ol className="mt-1 space-y-1.5">
              {result.top3.map((t) => (
                <li key={t.label} className="flex items-center gap-3 text-sm">
                  <span className="w-24 shrink-0">{t.label}</span>
                  <span className="h-2 flex-1 overflow-hidden rounded-full bg-muted" aria-hidden><span className="block h-full bg-primary" style={{ width: `${t.score * 100}%` }} /></span>
                  <span className="w-14 text-right tabular-nums">{formatPercent(t.score)}</span>
                </li>
              ))}
            </ol>
            <p className="mt-3 text-xs text-muted-foreground">Response latency: {formatMs(result.latencyMs)}</p>
          </section>
        )}
      </CardContent>
    </Card>
  );
}
