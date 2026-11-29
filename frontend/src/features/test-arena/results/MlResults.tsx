import type { Run } from '@/types';
import { ErrorState } from '@/components/common/States';
import { ConfusionMatrix } from './ConfusionMatrix';
import { LatencyCard } from './LatencyCard';
import { TotalsNote } from './TotalsNote';
import { DriftTable } from './ml/DriftTable';
import { FairnessTable } from './ml/FairnessTable';
import { FindingsList } from './ml/FindingsList';
import { MlCheckTable } from './ml/MlCheckTable';
import { ModelDetails } from './ml/ModelDetails';
import { ReliabilityChart } from './ml/ReliabilityChart';
import { WorstErrorsTable } from './ml/WorstErrorsTable';

/** The results of a classifier run: findings first, then the numbers behind them. There are no per-case results to drill into. */
export function MlResults({ run }: { run: Run }) {
  const r = run.report;
  if (!r) return <ErrorState message="This run has no audit report. It may have been saved before classifier reports existed." />;
  const labels: [string, string] = r.confusionMatrix ? [r.confusionMatrix.labels[0], r.confusionMatrix.labels[1]] : ['negative', r.settings.positiveLabel];
  return (
    <div className="space-y-5">
      {r.error && <p role="alert" className="rounded-md border border-amber-300 bg-amber-50 p-3 text-sm text-amber-950">The model could not be fully scored: {r.error}. Checks that need those scores are ERROR, which counts as FAIL.</p>}
      <FindingsList findings={r.findings} />
      <TotalsNote totals={run.totals} unit="checks (one verdict per check)" />
      <div className="grid gap-5 lg:grid-cols-[1fr_16rem]">
        <MlCheckTable checks={run.checks} />
        <LatencyCard latency={run.latency} />
      </div>
      <div className="grid gap-5 lg:grid-cols-2">
        {r.confusionMatrix && r.classMetrics && <ConfusionMatrix matrix={r.confusionMatrix} metrics={r.classMetrics} />}
        {r.calibration && <ReliabilityChart bins={r.calibration.bins} ece={r.calibration.ece.estimate} brier={r.calibration.brier} />}
      </div>
      {r.fairness && <FairnessTable declared={r.fairness.declared} attributes={r.fairness.attributes} worst={r.fairness.worst} minRows={r.settings.minGroupRows} minPositives={r.settings.minGroupPositives} />}
      {r.drift && r.drift.features.length > 0 && <DriftTable features={r.drift.features} currentName={r.datasets.current.name} />}
      {r.worstErrors && r.worstErrors.length > 0 && <WorstErrorsTable errors={r.worstErrors} labels={labels} />}
      <ModelDetails report={r} />
    </div>
  );
}
