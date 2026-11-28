import { useState } from 'react';
import { Sparkles } from 'lucide-react';
import { Button } from '@/components/ui/Button';
import { Input, Textarea } from '@/components/ui/Field';
import { Modal } from '@/components/ui/Modal';
import { generateConversationCases, type GenerateConversationsResult } from '@/services';

export const MIN_CONTEXT = 300;
export const MAX_CONTEXT = 40_000;
const MAX_CASES = 20;
const MAX_TURNS = 4;

interface Props {
  open: boolean;
  testSetId: string;
  onClose: () => void;
  onDone: (result: GenerateConversationsResult) => void;
}

/** Conversational only: paste the policy text the bot should answer from, and let the LLM write test conversations. */
export function GenerateConversationsModal({ open, testSetId, onClose, onDone }: Props) {
  const [context, setContext] = useState('');
  const [count, setCount] = useState(10);
  const [maxTurns, setMaxTurns] = useState(3);
  const [includeRefusals, setIncludeRefusals] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();

  const length = context.trim().length;
  const problem = length > 0 && length < MIN_CONTEXT ? `Paste at least ${MIN_CONTEXT} characters (you have ${length}).`
    : length > MAX_CONTEXT ? `The text is longer than ${MAX_CONTEXT.toLocaleString('en-IN')} characters.`
    : !Number.isInteger(count) || count < 1 || count > MAX_CASES ? `Number of conversations: a whole number from 1 to ${MAX_CASES}.`
    : !Number.isInteger(maxTurns) || maxTurns < 1 || maxTurns > MAX_TURNS ? `Turns per conversation: a whole number from 1 to ${MAX_TURNS}.` : undefined;

  const close = () => { if (!busy) { setError(undefined); onClose(); } };
  const submit = async () => {
    if (problem || length < MIN_CONTEXT) return;
    setBusy(true); setError(undefined);
    try {
      const result = await generateConversationCases(testSetId, { context: context.trim(), count, maxTurns, includeRefusals });
      setContext('');
      onDone(result); onClose();
    } catch (e) { setError(e instanceof Error ? e.message : 'Could not generate test conversations.'); }
    finally { setBusy(false); }
  };

  return (
    <Modal open={open} title="Generate test conversations with AI" onClose={close}>
      <div className="space-y-4">
        <p className="text-sm text-muted-foreground">
          Paste the policy text the bot should answer from. An LLM writes conversations from it: single questions, follow-up conversations that need earlier context,
          and (optionally) requests the bot must refuse. Every conversation starts as <strong>unreviewed</strong>: check each one before you publish.
        </p>
        <div>
          <Textarea label="Policy text" rows={9} value={context} disabled={busy} onChange={(e) => setContext(e.target.value)}
            placeholder="Paste text from the policy documents here (no file upload)." />
          <p className={`mt-1 text-xs ${length > MAX_CONTEXT ? 'text-red-800' : 'text-muted-foreground'}`} aria-live="polite">
            {length.toLocaleString('en-IN')} / {MAX_CONTEXT.toLocaleString('en-IN')} characters (at least {MIN_CONTEXT})
          </p>
        </div>
        <div className="grid gap-3 sm:grid-cols-2">
          <Input label={`Conversations (1-${MAX_CASES})`} type="number" min={1} max={MAX_CASES} value={count} disabled={busy} onChange={(e) => setCount(Number(e.target.value))} />
          <Input label={`Max turns per conversation (1-${MAX_TURNS})`} type="number" min={1} max={MAX_TURNS} value={maxTurns} disabled={busy} onChange={(e) => setMaxTurns(Number(e.target.value))} />
        </div>
        <label className="inline-flex items-center gap-2 text-sm">
          <input type="checkbox" checked={includeRefusals} disabled={busy} onChange={(e) => setIncludeRefusals(e.target.checked)} />
          Include refusal cases (out-of-scope, account-specific, advice, sensitive data)
        </label>
        {problem && <p role="alert" className="text-sm text-red-800">{problem}</p>}
        {error && <p role="alert" className="rounded-md border border-red-300 bg-red-50 p-3 text-sm text-red-900">{error}</p>}
        {busy && <p role="status" className="text-sm font-medium">Writing {count} conversations. This can take up to a minute, please keep this window open.</p>}
        <div className="flex justify-end gap-2">
          <Button variant="outline" onClick={close} disabled={busy}>Cancel</Button>
          <Button onClick={submit} loading={busy} disabled={Boolean(problem) || length < MIN_CONTEXT}><Sparkles className="h-4 w-4" aria-hidden />Generate</Button>
        </div>
      </div>
    </Modal>
  );
}
