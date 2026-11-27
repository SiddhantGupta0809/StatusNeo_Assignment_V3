import type { RunProgress as RunProgressState } from '@/types';
import { Progress } from '@/components/ui/Progress';

export function RunProgress({ progress }: { progress: RunProgressState }) {
  return (
    <div className="space-y-2" aria-live="polite">
      <p className="text-sm font-medium">Running case {progress.current}/{progress.total}</p>
      <Progress value={progress.current} max={progress.total} label="Test run progress" />
    </div>
  );
}
