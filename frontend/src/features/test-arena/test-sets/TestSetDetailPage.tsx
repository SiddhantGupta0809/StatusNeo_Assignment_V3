import { useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { ArrowLeft, GitBranch, Lock, Plus, Rocket, Sparkles } from 'lucide-react';
import type { TestCase } from '@/types';
import { BOT_TYPE_META } from '@/config/botTypes';
import { Button } from '@/components/ui/Button';
import { Tooltip } from '@/components/ui/Tooltip';
import { BotTypeTag, TestSetStatusBadge } from '@/components/common/StatusBadges';
import { ErrorState, LoadingState } from '@/components/common/States';
import { addTestCase, createNewVersion, deleteTestCase, getTestSet, markCaseReviewed, publishTestSet, updateTestCase } from '@/services';
import { shortHash } from '@/lib/format';
import { useAsync } from '@/hooks/useAsync';
import { CaseCard } from './CaseCard';
import { GenerateCasesModal } from './GenerateCasesModal';
import { GenerateConversationsModal } from './GenerateConversationsModal';
import { newTestCase } from './newTestCase';

/** 2a (detail). View/edit one test set's cases, review them, and publish or version it. */
export function TestSetDetailPage() {
  const { testSetId = '' } = useParams();
  const navigate = useNavigate();
  const ts = useAsync(() => getTestSet(testSetId), [testSetId]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();
  const [genOpen, setGenOpen] = useState(false);
  const [notice, setNotice] = useState<string>();

  if (ts.loading && !ts.data) return <LoadingState label="Loading test set" />;
  if (ts.error || !ts.data) return <ErrorState message={ts.error ?? 'Test set not found'} onRetry={ts.reload} />;
  const set = ts.data;
  const locked = set.status === 'published';
  const pending = set.cases.filter((c) => !c.reviewed).length;
  const publishBlocked = pending > 0 || set.cases.length === 0;
  const blockedReason = set.cases.length === 0 ? (set.botType === 'classifier' ? 'Add the dataset case before publishing.' : 'Add at least one case before publishing.') : `${pending} case${pending === 1 ? '' : 's'} still need review.`;

  const act = async (fn: () => Promise<unknown>, after?: () => void) => {
    setBusy(true); setError(undefined);
    try { await fn(); after ? after() : ts.reload(); }
    catch (e) { setError(e instanceof Error ? e.message : 'Action failed.'); }
    finally { setBusy(false); }
  };
  const addCase = () => act(() => addTestCase(set.id, newTestCase(set.botType, `case-${Date.now().toString(36)}`)));

  return (
    <>
      <Link to="/test-arena/test-sets" className="mb-3 inline-flex items-center gap-1 text-sm text-primary hover:underline"><ArrowLeft className="h-4 w-4" aria-hidden />All test sets</Link>
      <div className="mb-4 flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="flex items-center gap-2 text-lg font-bold">{locked && <Lock className="h-4 w-4" aria-label="Locked" />}{set.name}</h2>
          <div className="mt-2 flex flex-wrap items-center gap-2 text-sm">
            <BotTypeTag botType={set.botType} /><span>v{set.version}</span><TestSetStatusBadge status={set.status} />
            <code title={set.checksum} className="text-xs">{shortHash(set.checksum)}</code>
            <span className="text-muted-foreground">{set.reviewedCount}/{set.caseCount} reviewed</span>
            {set.sourceDocument && <span className="text-muted-foreground">Source: {set.sourceDocument}</span>}
          </div>
          <p className="mt-1 text-xs text-muted-foreground">Bot type is fixed: this set can only be run against {BOT_TYPE_META[set.botType].label} bots.</p>
        </div>
        <div className="flex flex-col items-end gap-1">
          {locked ? (
            <Button loading={busy} onClick={() => act(() => createNewVersion(set.id).then((d) => navigate(`/test-arena/test-sets/${d.id}`)), () => undefined)}><GitBranch className="h-4 w-4" aria-hidden />Create new version</Button>
          ) : (
            <>
              <Tooltip content={blockedReason} disabled={!publishBlocked}>
                <Button disabled={publishBlocked} loading={busy} onClick={() => act(() => publishTestSet(set.id))}><Rocket className="h-4 w-4" aria-hidden />Publish</Button>
              </Tooltip>
              {publishBlocked && <p className="text-xs text-amber-900">Publish is disabled: {blockedReason}</p>}
            </>
          )}
        </div>
      </div>

      {locked && <p role="note" className="mb-4 flex items-center gap-2 rounded-md border border-purple-300 bg-purple-50 p-3 text-sm text-purple-950"><Lock className="h-4 w-4" aria-hidden />This test set is published and locked. It is read-only so results stay comparable. Use “Create new version” to make an editable draft.</p>}
      {notice && <p role="status" className="mb-3 rounded-md border border-green-300 bg-green-50 p-3 text-sm text-green-950">{notice}</p>}
      {error && <p role="alert" className="mb-3 rounded-md border border-red-300 bg-red-50 p-3 text-sm text-red-900">{error}</p>}

      <ul className="space-y-2">
        {set.cases.map((c) => (
          <li key={`${c.id}-${c.reviewed}`}>
            <CaseCard
              testCase={c} readOnly={locked}
              onSave={async (next: TestCase) => { await act(() => updateTestCase(set.id, next)); }}
              onReview={async (id) => { await act(() => markCaseReviewed(set.id, id)); }}
              onDelete={async (id) => { await act(() => deleteTestCase(set.id, id)); }}
            />
          </li>
        ))}
      </ul>
      {!locked && (set.botType !== 'classifier' || set.cases.length === 0) && (
        <div className="mt-3 flex flex-wrap gap-2">
          <Button variant="outline" onClick={addCase} disabled={busy}><Plus className="h-4 w-4" aria-hidden />{set.botType === 'classifier' ? 'Add the dataset case' : 'Add case'}</Button>
          {(set.botType === 'rag' || set.botType === 'conversational') && <Button variant="outline" onClick={() => setGenOpen(true)} disabled={busy}><Sparkles className="h-4 w-4" aria-hidden />Generate with AI</Button>}
        </div>
      )}
      {set.botType === 'conversational' && (
        <GenerateConversationsModal
          open={genOpen} testSetId={set.id} onClose={() => setGenOpen(false)}
          onDone={(r) => { setNotice(`Added ${r.added} unreviewed conversation${r.added === 1 ? '' : 's'} (${r.singleTurn} single-turn, ${r.multiTurn} multi-turn, ${r.refusals} refusal). Review each one before publishing.`); ts.reload(); }}
        />
      )}
      <GenerateCasesModal
        open={genOpen && set.botType === 'rag'} testSetId={set.id} onClose={() => setGenOpen(false)}
        onDone={(r) => { setNotice(`Added ${r.added} unreviewed case${r.added === 1 ? '' : 's'} (${r.inScope} in scope, ${r.outOfScope} out of scope). Review each one before publishing.`); ts.reload(); }}
      />
    </>
  );
}
