import { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { Play } from 'lucide-react';
import type { BotType } from '@/types';
import { Button } from '@/components/ui/Button';
import { Card, CardContent } from '@/components/ui/Card';
import { Select } from '@/components/ui/Select';
import { BotSelector } from '@/components/common/BotSelector';
import { EmptyState, ErrorState } from '@/components/common/States';
import { getPublishedTestSets, getTestSet, getThresholds, startRun } from '@/services';
import { useAsync } from '@/hooks/useAsync';
import { Modal } from '@/components/ui/Modal';
import { countBotCalls } from '@/lib/runCost';
import { shortHash } from '@/lib/format';
import { CheckList } from './CheckList';

/** RAG and conversational bots can be run. Classifier test sets exist, but their runs are coming soon. */
const RUNNABLE: readonly BotType[] = ['rag', 'conversational'];

/** 2b. Run Configuration: Bot Type -> Bot Name -> (published) Test Set, then run. */
export function RunConfigPage() {
  const navigate = useNavigate();
  const [botType, setBotType] = useState<BotType | ''>('');
  const [botId, setBotId] = useState('');
  const [testSetId, setTestSetId] = useState('');
  const [starting, setStarting] = useState(false);
  const [error, setError] = useState<string>();
  const [confirmOpen, setConfirmOpen] = useState(false);

  // Published sets for the selected type ONLY. Draft sets can never be run.
  const sets = useAsync(() => getPublishedTestSets(botType as BotType), [botType], botType !== '');
  const checks = useAsync(() => getThresholds(botType as BotType), [botType], botType !== '');
  const noSets = botType !== '' && !sets.loading && sets.data?.length === 0;
  const runnable = botType !== '' && RUNNABLE.includes(botType);
  // A conversational run calls the bot once per turn (each call may cost a paid web search): show the count and ask first.
  const needsConfirm = botType === 'conversational';
  const chosen = useAsync(() => getTestSet(testSetId), [testSetId], needsConfirm && testSetId !== '');
  const cost = chosen.data ? countBotCalls(chosen.data.cases) : undefined;

  const start = async () => {
    if (!botType) return;
    setError(undefined); setStarting(true); setConfirmOpen(false);
    try {
      // The Engine runs the test in the background; the results page shows live progress.
      const { runId } = await startRun({ botType, botId, testSetId });
      navigate(`/test-arena/results/${runId}`);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'The run could not be started.');
      setStarting(false);
    }
  };

  return (
    <div className="space-y-5">
      <Card><CardContent className="space-y-4">
        <div className="flex flex-wrap gap-4">
          <BotSelector botType={botType} botId={botId} onBotTypeChange={(t) => { setBotType(t); setTestSetId(''); }} onBotIdChange={setBotId} />
          <Select
            label="3. Test Set (published only)" value={testSetId} onChange={setTestSetId} className="min-w-[16rem]"
            disabled={!botType || sets.loading || noSets}
            placeholder={!botType ? 'Select a bot type first' : sets.loading ? 'Loading test sets…' : noSets ? 'No published test sets' : 'Select a test set'}
            options={(sets.data ?? []).map((s) => ({ value: s.id, label: `${s.name} (v${s.version}, ${shortHash(s.checksum)})` }))}
            hint="Only published test sets for the selected bot type are listed."
          />
        </div>
        {botType && !runnable && (
          <p role="note" className="rounded-md border border-amber-300 bg-amber-50 p-3 text-sm text-amber-950">Running tests for this bot type is coming soon. Only RAG bots can be run right now.</p>
        )}
        {noSets && (
          <EmptyState title="No published test sets for this bot type" description="A test set must be fully reviewed and published before it can be run." action={<Link className="text-sm font-medium text-primary underline" to="/test-arena/test-sets">Go to Test Set Management</Link>} />
        )}
        {error && <p role="alert" className="rounded-md border border-red-300 bg-red-50 p-3 text-sm text-red-900">{error}</p>}
        <Button onClick={needsConfirm ? () => setConfirmOpen(true) : start} loading={starting} disabled={!runnable || !botId || !testSetId || (needsConfirm && !cost)}><Play className="h-4 w-4" aria-hidden />Run Test</Button>
      </CardContent></Card>

      <Modal open={confirmOpen} title="Start this run?" onClose={() => setConfirmOpen(false)}>
        <div className="space-y-4">
          <p className="text-sm">
            This run will call the bot <strong>{cost?.calls ?? 0} times</strong> ({cost?.conversations ?? 0} conversation{cost?.conversations === 1 ? '' : 's'}, turn by turn).
            Each call may trigger a paid web search at the bot, and an LLM judge scores every conversation. A run of about ten conversations usually costs cents to a dollar or so, so start small.
          </p>
          <div className="flex justify-end gap-2">
            <Button variant="outline" onClick={() => setConfirmOpen(false)}>Cancel</Button>
            <Button onClick={start} loading={starting}><Play className="h-4 w-4" aria-hidden />Start run</Button>
          </div>
        </div>
      </Modal>

      {botType && checks.error && <ErrorState message={checks.error} onRetry={checks.reload} />}
      {botType && checks.data && <CheckList checks={checks.data} />}
    </div>
  );
}
