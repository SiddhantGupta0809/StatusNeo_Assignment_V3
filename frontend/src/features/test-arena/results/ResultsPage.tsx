import { useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { BotTypeTag } from '@/components/common/StatusBadges';
import { EmptyState, ErrorState, LoadingState } from '@/components/common/States';
import { Select } from '@/components/ui/Select';
import { getRun, getRuns } from '@/services';
import { useAsync } from '@/hooks/useAsync';
import { shortHash } from '@/lib/format';
import { CaseDetailDrawer } from './CaseDetailDrawer';
import { CaseResultsTable, type CaseFilters } from './CaseResultsTable';
import { CheckSummaryTable } from './CheckSummaryTable';
import { ConfusionMatrix } from './ConfusionMatrix';
import { LatencyCard } from './LatencyCard';
import { RunPicker } from './RunPicker';
import { TotalsNote } from './TotalsNote';
import { VerdictBanner } from './VerdictBanner';

/**
 * 2c. Results & Verdict.
 * Two-click rule: click 1 = "Show failing" / "Show failures only"; click 2 = "View evidence" opens the case drawer.
 */
export function ResultsPage() {
  const { runId } = useParams();
  const navigate = useNavigate();
  const runs = useAsync(() => getRuns(), []);
  const run = useAsync(() => getRun(runId!), [runId], Boolean(runId));
  const [filters, setFilters] = useState<CaseFilters>({ failuresOnly: false, checkId: '' });
  const [open, setOpen] = useState<{ caseId: string; checkId: string }>();

  const showFailures = (checkId: string) => {
    setFilters({ failuresOnly: true, checkId });
    document.getElementById('case-results')?.scrollIntoView({ behavior: 'smooth' });
  };

  const picker = (
    <div className="mb-4 flex flex-wrap items-end gap-3">
      <Select
        label="Run" value={runId ?? ''} onChange={(id) => { setFilters({ failuresOnly: false, checkId: '' }); navigate(id ? `/test-arena/results/${id}` : '/test-arena/results'); }}
        placeholder="Select a run" className="min-w-[22rem]" disabled={runs.loading}
        options={(runs.data ?? []).map((r) => ({ value: r.id, label: r.name }))}
      />
    </div>
  );

  if (!runId) {
    return (
      <>
        {picker}
        {runs.loading && <LoadingState label="Loading runs" />}
        {runs.error && <ErrorState message={runs.error} onRetry={runs.reload} />}
        {runs.data?.length === 0 && <EmptyState title="No runs yet" description="Start a run from Run Configuration to see its verdict here." action={<Link className="text-sm font-medium text-primary underline" to="/test-arena/run">Go to Run Configuration</Link>} />}
        {runs.data && runs.data.length > 0 && <RunPicker runs={runs.data} />}
      </>
    );
  }

  if (run.loading) return <>{picker}<LoadingState label="Loading results" /></>;
  if (run.error || !run.data) return <>{picker}<ErrorState message={run.error ?? 'Run not found'} onRetry={run.reload} /></>;

  const r = run.data;
  const selected = open ? r.caseResults.find((c) => c.caseId === open.caseId) : undefined;
  return (
    <div className="space-y-5">
      {picker}
      <VerdictBanner run={r} />
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <BotTypeTag botType={r.botType} /><span><strong>{r.botName}</strong> tested on <strong>{r.testSetName}</strong> v{r.testSetVersion}</span>
        <code title={r.testSetChecksum} className="text-xs">{shortHash(r.testSetChecksum)}</code>
      </div>
      <TotalsNote totals={r.totals} />
      <div className="grid gap-5 lg:grid-cols-[1fr_16rem]">
        <CheckSummaryTable checks={r.checks} onShowFailures={showFailures} />
        <LatencyCard latency={r.latency} />
      </div>
      {r.confusionMatrix && r.classMetrics && <ConfusionMatrix matrix={r.confusionMatrix} metrics={r.classMetrics} />}
      <CaseResultsTable cases={r.caseResults} checks={r.checks} filters={filters} onFiltersChange={setFilters} onOpen={(caseId, checkId) => setOpen({ caseId, checkId })} />
      <CaseDetailDrawer
        caseResult={selected} checks={r.checks} focusCheckId={open?.checkId ?? ''}
        onFocusCheck={(checkId) => open && setOpen({ ...open, checkId })} onClose={() => setOpen(undefined)}
      />
    </div>
  );
}
