import type { Report, ReportFilter, Run } from '@/types';
import { delay, clone } from './delay';
import { getDb } from './mock/store';

/** GET /reports?search=&botType=&result= -> Report[] (newest first) */
export async function getReports(filter: ReportFilter = {}): Promise<Report[]> {
  await delay();
  const q = filter.search?.trim().toLowerCase();
  return getDb().runs
    .map<Report>((r) => ({
      id: `rep-${r.id}`, name: r.name, botType: r.botType, botName: r.botName, runId: r.id,
      result: r.outcome === 'certified' ? 'pass' : 'fail', createdAt: r.startedAt,
    }))
    .filter((r) => (!q || r.name.toLowerCase().includes(q))
      && (!filter.botType || filter.botType === 'all' || r.botType === filter.botType)
      && (!filter.result || filter.result === 'all' || r.result === filter.result));
}

/** GET /reports/{reportId}/data -> Run. Everything needed to build the .xlsx (generated client-side with SheetJS). */
export async function getReportData(reportId: string): Promise<Run> {
  await delay(300);
  const run = getDb().runs.find((r) => `rep-${r.id}` === reportId);
  if (!run) throw new Error(`Report ${reportId} not found`);
  return clone(run);
}
