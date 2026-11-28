import { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { Play } from 'lucide-react';
import type { BotType, RunProgress as RunProgressState } from '@/types';
import { Button } from '@/components/ui/Button';
import { Card, CardContent } from '@/components/ui/Card';
import { Select } from '@/components/ui/Select';
import { BotSelector } from '@/components/common/BotSelector';
import { EmptyState, ErrorState } from '@/components/common/States';
import { getPublishedTestSets, getThresholds, runTest } from '@/services';
import { useAsync } from '@/hooks/useAsync';
import { shortHash } from '@/lib/format';
import { CheckList } from './CheckList';
import { RunProgress } from './RunProgress';

/** 2b. Run Configuration: Bot Type -> Bot Name -> (published) Test Set, then run. */
export function RunConfigPage() {
  const navigate = useNavigate();
  const [botType, setBotType] = useState<BotType | ''>('');
  const [botId, setBotId] = useState('');
  const [testSetId, setTestSetId] = useState('');
  const [progress, setProgress] = useState<RunProgressState>();
  const [error, setError] = useState<string>();

  // Published sets for the selected type ONLY. Draft sets can never be run.
  const sets = useAsync(() => getPublishedTestSets(botType as BotType), [botType], botType !== '');
  const checks = useAsync(() => getThresholds(botType as BotType), [botType], botType !== '');
  const running = progress !== undefined;
  const noSets = botType !== '' && !sets.loading && sets.data?.length === 0;

  const start = async () => {
    if (!botType) return;
    setError(undefined); setProgress({ current: 0, total: 1 });
    try {
      const run = await runTest({ botType, botId, testSetId }, setProgress);
      navigate(`/test-arena/results/${run.id}`);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'The run failed.');
      setProgress(undefined);
    }
  };

  return (
    <div className="space-y-5">
      <Card><CardContent className="space-y-4">
        <div className="flex flex-wrap gap-4">
          <BotSelector source="mock" botType={botType} botId={botId} onBotTypeChange={(t) => { setBotType(t); setTestSetId(''); }} onBotIdChange={setBotId} />
          <Select
            label="3. Test Set (published only)" value={testSetId} onChange={setTestSetId} className="min-w-[16rem]"
            disabled={!botType || sets.loading || noSets}
            placeholder={!botType ? 'Select a bot type first' : sets.loading ? 'Loading test sets…' : noSets ? 'No published test sets' : 'Select a test set'}
            options={(sets.data ?? []).map((s) => ({ value: s.id, label: `${s.name} (v${s.version}, ${shortHash(s.checksum)})` }))}
            hint="Only published test sets for the selected bot type are listed."
          />
        </div>
        {noSets && (
          <EmptyState title="No published test sets for this bot type" description="A test set must be fully reviewed and published before it can be run." action={<Link className="text-sm font-medium text-primary underline" to="/test-arena/test-sets">Go to Test Set Management</Link>} />
        )}
        {error && <p role="alert" className="rounded-md border border-red-300 bg-red-50 p-3 text-sm text-red-900">{error}</p>}
        {running ? <RunProgress progress={progress} /> : (
          <Button onClick={start} disabled={!botType || !botId || !testSetId}><Play className="h-4 w-4" aria-hidden />Run Test</Button>
        )}
      </CardContent></Card>

      {botType && checks.error && <ErrorState message={checks.error} onRetry={checks.reload} />}
      {botType && checks.data && <CheckList checks={checks.data} />}
    </div>
  );
}
