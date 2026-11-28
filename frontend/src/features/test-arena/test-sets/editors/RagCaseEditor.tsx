import { Plus, Trash2 } from 'lucide-react';
import type { RagTestCase } from '@/types';
import { Button } from '@/components/ui/Button';
import { Input, Textarea } from '@/components/ui/Field';
import type { EditorProps } from './types';

/** RAG format: question, expected answer, expected source document(s)/page(s). */
export function RagCaseEditor({ value, onChange, readOnly }: EditorProps<RagTestCase>) {
  const setSource = (i: number, patch: Partial<RagTestCase['expectedSources'][number]>) =>
    onChange({ ...value, expectedSources: value.expectedSources.map((s, j) => (j === i ? { ...s, ...patch } : s)) });
  return (
    <div className="space-y-3">
      <Textarea label="Question" rows={2} value={value.question} disabled={readOnly} onChange={(e) => onChange({ ...value, question: e.target.value })} />
      <Textarea label="Expected answer" rows={3} value={value.expectedAnswer} disabled={readOnly} onChange={(e) => onChange({ ...value, expectedAnswer: e.target.value })} />
      <Textarea
        label="Source passage (optional)" rows={4} value={value.expectedContext ?? ''} disabled={readOnly}
        placeholder="The text of the document the answer comes from. The checks compare this text with what the bot retrieved, so a page shift does not fail the case."
        onChange={(e) => onChange({ ...value, expectedContext: e.target.value })}
      />
      <fieldset className="space-y-2">
        <legend className="text-xs font-semibold text-muted-foreground">Expected source document(s) / page(s)</legend>
        {value.expectedSources.length === 0 && <p className="text-sm text-muted-foreground">No sources: this question is intentionally out of scope, so citation checks will be NOT APPLICABLE.</p>}
        {value.expectedSources.map((s, i) => (
          <div key={i} className="flex flex-wrap items-end gap-2">
            <div className="min-w-[14rem] flex-1"><Input label="Document" value={s.document} disabled={readOnly} onChange={(e) => setSource(i, { document: e.target.value })} /></div>
            <div className="w-24"><Input label="Page" type="number" min={1} value={s.page} disabled={readOnly} onChange={(e) => setSource(i, { page: Number(e.target.value) })} /></div>
            {!readOnly && <Button variant="ghost" size="sm" aria-label={`Remove source ${i + 1}`} onClick={() => onChange({ ...value, expectedSources: value.expectedSources.filter((_, j) => j !== i) })}><Trash2 className="h-4 w-4" aria-hidden /></Button>}
          </div>
        ))}
        {!readOnly && <Button variant="outline" size="sm" onClick={() => onChange({ ...value, expectedSources: [...value.expectedSources, { document: '', page: 1 }] })}><Plus className="h-4 w-4" aria-hidden />Add source</Button>}
      </fieldset>
    </div>
  );
}
