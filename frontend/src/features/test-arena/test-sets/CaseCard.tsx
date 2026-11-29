import { useState } from 'react';
import { CheckCheck, ChevronDown, ChevronRight, Save, Trash2 } from 'lucide-react';
import type { TestCase } from '@/types';
import { Button } from '@/components/ui/Button';
import { Card } from '@/components/ui/Card';
import { shortId } from '@/lib/format';
import { OriginBadge, ReviewBadge } from './CaseBadges';
import { TestCaseEditor } from './editors/TestCaseEditor';

const headline = (c: TestCase): string =>
  c.botType === 'rag' ? c.question : c.botType === 'conversational' ? c.title : `${c.scoringDataset || 'No scoring dataset'} → drift against ${c.currentDataset || 'no current dataset'}`;

interface Props {
  testCase: TestCase;
  readOnly: boolean;
  defaultOpen?: boolean;
  onSave: (c: TestCase) => Promise<void>;
  onReview: (id: string) => Promise<void>;
  onDelete?: (id: string) => Promise<void>;
}

/** One test case: summary row + expandable editor (read-only when the set is published). */
export function CaseCard({ testCase, readOnly, defaultOpen = false, onSave, onReview, onDelete }: Props) {
  const [open, setOpen] = useState(defaultOpen);
  const [draft, setDraft] = useState(testCase);
  const [busy, setBusy] = useState<'save' | 'review' | 'delete'>();
  const dirty = JSON.stringify(draft) !== JSON.stringify(testCase);

  const run = async (kind: 'save' | 'review' | 'delete', fn: () => Promise<void>) => { setBusy(kind); try { await fn(); } finally { setBusy(undefined); } };

  return (
    <Card>
      <div className="flex flex-wrap items-center gap-2 px-4 py-3">
        <button onClick={() => setOpen(!open)} aria-expanded={open} className="flex min-w-0 flex-1 items-center gap-2 text-left">
          {open ? <ChevronDown className="h-4 w-4 shrink-0" aria-hidden /> : <ChevronRight className="h-4 w-4 shrink-0" aria-hidden />}
          <span title={testCase.id} className="shrink-0 font-mono text-xs text-muted-foreground">{shortId(testCase.id)}</span>
          <span className="truncate text-sm font-medium">{headline(testCase) || 'New case'}</span>
        </button>
        <OriginBadge origin={testCase.origin} />
        <ReviewBadge reviewed={testCase.reviewed} />
        {!readOnly && !testCase.reviewed && (
          <Button size="sm" variant="outline" loading={busy === 'review'} onClick={() => run('review', () => onReview(testCase.id))}>
            <CheckCheck className="h-3.5 w-3.5" aria-hidden />Mark as reviewed
          </Button>
        )}
        {!readOnly && onDelete && (
          <Button size="sm" variant="outline" aria-label={`Delete case ${testCase.id}`} loading={busy === 'delete'} onClick={() => run('delete', () => onDelete(testCase.id))}>
            <Trash2 className="h-3.5 w-3.5" aria-hidden />Delete
          </Button>
        )}
      </div>
      {open && (
        <div className="space-y-3 border-t px-4 py-4">
          <TestCaseEditor value={draft} onChange={setDraft} readOnly={readOnly} />
          {!readOnly && (
            <div className="flex justify-end">
              <Button size="sm" disabled={!dirty} loading={busy === 'save'} onClick={() => run('save', () => onSave(draft))}><Save className="h-4 w-4" aria-hidden />Save changes</Button>
            </div>
          )}
        </div>
      )}
    </Card>
  );
}
