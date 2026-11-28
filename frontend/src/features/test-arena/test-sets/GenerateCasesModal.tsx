import { useRef, useState } from 'react';
import { Sparkles } from 'lucide-react';
import { Button } from '@/components/ui/Button';
import { Input } from '@/components/ui/Field';
import { Modal } from '@/components/ui/Modal';
import { generateTestCases, type GenerateResult } from '@/services';

const MAX_MB = 20;
const MAX_CASES = 50;

interface Props {
  open: boolean;
  testSetId: string;
  onClose: () => void;
  onDone: (result: GenerateResult) => void;
}

/** RAG only: upload the PDF the bot answers from, and let the LLM write question/answer cases from it. */
export function GenerateCasesModal({ open, testSetId, onClose, onDone }: Props) {
  const fileRef = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File>();
  const [count, setCount] = useState(30);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();

  const problem = file && !file.name.toLowerCase().endsWith('.pdf') ? 'Please choose a PDF file.'
    : file && file.size > MAX_MB * 1024 * 1024 ? `The PDF is larger than ${MAX_MB} MB.`
    : count < 1 || count > MAX_CASES || !Number.isInteger(count) ? `Enter a whole number from 1 to ${MAX_CASES}.` : undefined;

  const close = () => { if (!busy) { setError(undefined); onClose(); } };
  const submit = async () => {
    if (!file || problem) return;
    setBusy(true); setError(undefined);
    try {
      const result = await generateTestCases(testSetId, file, count);
      setFile(undefined); if (fileRef.current) fileRef.current.value = '';
      onDone(result); onClose();
    } catch (e) { setError(e instanceof Error ? e.message : 'Could not generate test cases.'); }
    finally { setBusy(false); }
  };

  return (
    <Modal open={open} title="Generate test cases with AI" onClose={close}>
      <div className="space-y-4">
        <p className="text-sm text-muted-foreground">
          Upload the PDF this bot answers from. An LLM reads it and writes question and expected-answer cases, with the source page for each.
          About 1 in 5 are out-of-scope questions the bot should refuse. Every generated case starts as <strong>unreviewed</strong>: check each one before you publish.
        </p>
        <div className="flex flex-col gap-1">
          <label htmlFor="gen-file" className="text-xs font-semibold text-muted-foreground">PDF document (max {MAX_MB} MB)</label>
          <input id="gen-file" ref={fileRef} type="file" accept="application/pdf,.pdf" disabled={busy}
            onChange={(e) => setFile(e.target.files?.[0])} className="text-sm file:mr-3 file:rounded-md file:border file:bg-card file:px-3 file:py-2 file:text-sm" />
        </div>
        <Input label={`Number of cases (1-${MAX_CASES})`} type="number" min={1} max={MAX_CASES} value={count} disabled={busy}
          onChange={(e) => setCount(Number(e.target.value))} />
        {problem && <p role="alert" className="text-sm text-red-800">{problem}</p>}
        {error && <p role="alert" className="rounded-md border border-red-300 bg-red-50 p-3 text-sm text-red-900">{error}</p>}
        {busy && <p role="status" className="text-sm font-medium">Reading the PDF and writing {count} cases. This can take up to a minute, please keep this window open.</p>}
        <div className="flex justify-end gap-2">
          <Button variant="outline" onClick={close} disabled={busy}>Cancel</Button>
          <Button onClick={submit} loading={busy} disabled={!file || Boolean(problem)}><Sparkles className="h-4 w-4" aria-hidden />Generate</Button>
        </div>
      </div>
    </Modal>
  );
}
