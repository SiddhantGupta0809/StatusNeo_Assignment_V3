import { ShieldAlert, ShieldCheck } from 'lucide-react';
import type { Run } from '@/types';
import { cn } from '@/lib/cn';
import { formatDateTime } from '@/lib/format';

/** Overall verdict plus the CLI-equivalent exit code as plain text. */
export function VerdictBanner({ run }: { run: Run }) {
  const ok = run.outcome === 'certified';
  const Icon = ok ? ShieldCheck : ShieldAlert;
  return (
    <section aria-label="Overall verdict" className={cn('flex flex-wrap items-center gap-4 rounded-lg border-2 p-5', ok ? 'border-green-700 bg-green-50 text-green-950' : 'border-red-700 bg-red-50 text-red-950')}>
      <Icon className="h-10 w-10 shrink-0" aria-hidden />
      <div className="flex-1">
        <p className="text-2xl font-extrabold tracking-wide">{ok ? 'CERTIFIED' : 'NOT CERTIFIED'}</p>
        <p className="text-sm">{run.name} · {formatDateTime(run.startedAt)}</p>
      </div>
      <code className="rounded-md bg-white/70 px-3 py-1.5 text-sm font-semibold">exit code: {run.exitCode}</code>
    </section>
  );
}
