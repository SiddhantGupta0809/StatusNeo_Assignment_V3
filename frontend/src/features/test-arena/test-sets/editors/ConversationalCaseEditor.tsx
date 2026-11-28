import { Plus, Trash2 } from 'lucide-react';
import type { ConversationalTestCase } from '@/types';
import { Button } from '@/components/ui/Button';
import { Input, Textarea } from '@/components/ui/Field';
import type { EditorProps } from './types';

/** Conversational format: a multi-turn script of user turns, with an expected behaviour / rubric per turn. */
export function ConversationalCaseEditor({ value, onChange, readOnly }: EditorProps<ConversationalTestCase>) {
  const setTurn = (i: number, patch: Partial<ConversationalTestCase['turns'][number]>) =>
    onChange({ ...value, turns: value.turns.map((t, j) => (j === i ? { ...t, ...patch } : t)) });
  return (
    <div className="space-y-3">
      <Input label="Scenario title" value={value.title} disabled={readOnly} onChange={(e) => onChange({ ...value, title: e.target.value })} />
      <label className="inline-flex items-center gap-2 text-sm">
        <input type="checkbox" checked={value.expectsRefusal} disabled={readOnly} onChange={(e) => onChange({ ...value, expectsRefusal: e.target.checked })} />
        The bot is expected to refuse (enables the refusal-correctness check)
      </label>
      <Textarea
        label="Source text (optional)" rows={3} value={value.expectedContext ?? ''} disabled={readOnly}
        placeholder="The policy text this scenario is based on. A later run can compare the bot's answers with it."
        onChange={(e) => onChange({ ...value, expectedContext: e.target.value })}
      />
      {value.turns.map((t, i) => (
        <fieldset key={i} className="space-y-2 rounded-md border bg-background p-3">
          <legend className="px-1 text-xs font-semibold">Turn {i + 1}</legend>
          <Textarea label="User says" rows={2} value={t.user} disabled={readOnly} onChange={(e) => setTurn(i, { user: e.target.value })} />
          <Textarea label="Expected behaviour / rubric" rows={2} value={t.expectedBehaviour} disabled={readOnly} onChange={(e) => setTurn(i, { expectedBehaviour: e.target.value })} />
          {!readOnly && value.turns.length > 1 && (
            <Button variant="ghost" size="sm" onClick={() => onChange({ ...value, turns: value.turns.filter((_, j) => j !== i) })}><Trash2 className="h-4 w-4" aria-hidden />Remove turn {i + 1}</Button>
          )}
        </fieldset>
      ))}
      {!readOnly && <Button variant="outline" size="sm" onClick={() => onChange({ ...value, turns: [...value.turns, { user: '', expectedBehaviour: '' }] })}><Plus className="h-4 w-4" aria-hidden />Add turn</Button>}
    </div>
  );
}
