import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Plus } from 'lucide-react';
import { BOT_TYPES, type BotType } from '@/types';
import { BOT_TYPE_META } from '@/config/botTypes';
import { Button } from '@/components/ui/Button';
import { Select } from '@/components/ui/Select';
import { EmptyState, ErrorState, LoadingState } from '@/components/common/States';
import { createNewVersion, createTestSet, getTestSets } from '@/services';
import { useAsync } from '@/hooks/useAsync';
import { NewTestSetModal } from './NewTestSetModal';
import { TestSetTable } from './TestSetTable';

/** 2a. Test Set Management: list filtered by bot type. */
export function TestSetsPage() {
  const navigate = useNavigate();
  const [botType, setBotType] = useState<BotType | ''>('');
  const [modalOpen, setModalOpen] = useState(false);
  const [busyId, setBusyId] = useState<string>();
  const [actionError, setActionError] = useState<string>();
  const sets = useAsync(() => getTestSets(botType || undefined), [botType]);

  const newVersion = async (id: string) => {
    setBusyId(id); setActionError(undefined);
    try { const draft = await createNewVersion(id); navigate(draft.id); }
    catch (e) { setActionError(e instanceof Error ? e.message : 'Could not create a new version.'); }
    finally { setBusyId(undefined); }
  };

  return (
    <>
      <div className="mb-4 flex flex-wrap items-end justify-between gap-3">
        <Select
          label="Bot Type" value={botType} onChange={(v) => setBotType(v as BotType | '')} placeholder="All bot types"
          options={BOT_TYPES.map((t) => ({ value: t, label: BOT_TYPE_META[t].label }))}
        />
        <Button onClick={() => setModalOpen(true)}><Plus className="h-4 w-4" aria-hidden />New test set</Button>
      </div>
      {actionError && <p role="alert" className="mb-3 rounded-md border border-red-300 bg-red-50 p-3 text-sm text-red-900">{actionError}</p>}
      {sets.loading && <LoadingState label="Loading test sets" />}
      {sets.error && <ErrorState message={sets.error} onRetry={sets.reload} />}
      {!sets.loading && sets.data?.length === 0 && (
        <EmptyState title="No test sets yet" description="Create a draft test set for this bot type to get started." action={<Button onClick={() => setModalOpen(true)}>New test set</Button>} />
      )}
      {!sets.loading && sets.data && sets.data.length > 0 && <TestSetTable testSets={sets.data} busyId={busyId} onCreateVersion={newVersion} />}
      <NewTestSetModal
        open={modalOpen} defaultType={botType || undefined} onClose={() => setModalOpen(false)}
        onCreate={async (input) => { const ts = await createTestSet(input); sets.reload(); navigate(ts.id); }}
      />
    </>
  );
}
