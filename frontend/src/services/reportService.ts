import type { Report, ReportFilter, Run } from '@/types';
import { apiGet } from './http';

/** GET /api/v1/reports?search=&botType=&result= -> Report[] (completed runs, newest first) */
export function getReports(filter: ReportFilter = {}): Promise<Report[]> {
  return apiGet<Report[]>('/api/v1/reports', {
    search: filter.search?.trim() || undefined,
    botType: filter.botType && filter.botType !== 'all' ? filter.botType : undefined,
    result: filter.result && filter.result !== 'all' ? filter.result : undefined,
  });
}

/** GET /api/v1/reports/{reportId}/data -> Run. Everything needed to build the .xlsx (generated client-side with SheetJS). */
export const getReportData = (reportId: string) => apiGet<Run>(`/api/v1/reports/${reportId}/data`);
