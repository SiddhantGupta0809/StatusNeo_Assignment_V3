import { useEffect, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { ExternalLink } from 'lucide-react';
import { BotTypeTag, RunStatusBadge } from '@/components/common/StatusBadges';
import { EmptyState, ErrorState, LoadingState } from '@/components/common/States';
import { Select } from '@/components/ui/Select';
import { getRun, getRuns } from '@/services';
import { useAsync } from '@/hooks/useAsync';
import { shortHash } from '@/lib/format';
import { CaseDetailDrawer } from './CaseDetailDrawer';
import { CaseResultsTable, type CaseFilters } from './CaseResultsTable';
import { CheckSummaryTable } from './CheckSummaryTable';
import { LatencyCard } from './LatencyCard';
import { MlResults } from './MlResults';
import { RunProgress } from '../run-config/RunProgress';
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

  // While the Engine is still working, refresh every 2 seconds.
  const status = run.data?.status;
  useEffect(() => {
    if (status !== 'queued' && status !== 'running') return;
    const t = setTimeout(run.reload, 2000);
    return () => clearTimeout(t);
  }, [run.data, status, run.reload]);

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

  if (run.loading && !run.data) return <>{picker}<LoadingState label="Loading results" /></>;
  if (!run.data) return <>{picker}<ErrorState message={run.error ?? 'Run not found'} onRetry={run.reload} /></>;

  const r = run.data;
  if (r.status === 'queued' || r.status === 'running') {
    return (
      <div className="space-y-4">
        {picker}
        <section aria-label="Run in progress" className="space-y-3 rounded-lg border bg-card p-5">
          <p className="flex flex-wrap items-center gap-2 font-semibold">{r.name} <RunStatusBadge status={r.status} /></p>
          <p className="text-sm text-muted-foreground">{r.botName} is being tested on {r.testSetName} v{r.testSetVersion}. {r.botType === 'classifier' ? 'The model is scored on the dataset and every metric is computed exactly (no LLM involved)' : 'The answers are scored by an LLM judge and code checks'}; this page updates by itself.</p>
          <RunProgress progress={r.progress} />
          {run.error && <p role="alert" className="text-sm text-red-900">Could not refresh just now: {run.error}</p>}
        </section>
      </div>
    );
  }
  if (r.status === 'failed') {
    return (
      <div className="space-y-4">
        {picker}
        <ErrorState message={`This run failed: ${r.error ?? 'unknown error'}. Start it again from Run Configuration.`} />
      </div>
    );
  }
  const selected = open ? r.caseResults.find((c) => c.caseId === open.caseId) : undefined;
  return (
    <div className="space-y-5">
      {picker}
      <VerdictBanner run={r} />
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <BotTypeTag botType={r.botType} /><span><strong>{r.botName}</strong> tested on <strong>{r.testSetName}</strong> v{r.testSetVersion}</span>
        <code title={r.testSetChecksum} className="text-xs">{shortHash(r.testSetChecksum)}</code>
        {r.judgeModel && <span className="text-muted-foreground">Judge: {r.judgeModel}</span>}
        {r.langsmithExperimentUrl && (
          <a href={r.langsmithExperimentUrl} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 font-medium text-primary hover:underline">
            LangSmith experiment<ExternalLink className="h-3.5 w-3.5" aria-hidden />
          </a>
        )}
      </div>
      {r.botType === 'classifier' ? <MlResults run={r} /> : (
        <>
          <TotalsNote totals={r.totals} />
          <div className="grid gap-5 lg:grid-cols-[1fr_16rem]">
            <CheckSummaryTable checks={r.checks} onShowFailures={showFailures} />
            <LatencyCard latency={r.latency} />
          </div>
          <CaseResultsTable cases={r.caseResults} checks={r.checks} filters={filters} onFiltersChange={setFilters} onOpen={(caseId, checkId) => setOpen({ caseId, checkId })} />
          <CaseDetailDrawer
            caseResult={selected} checks={r.checks} focusCheckId={open?.checkId ?? ''}
            onFocusCheck={(checkId) => open && setOpen({ ...open, checkId })} onClose={() => setOpen(undefined)}
          />
        </>
      )}
    </div>
  );
}
