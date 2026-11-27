import { useState } from 'react';
import type { Report, ReportFilter } from '@/types';
import { PageHeader } from '@/components/common/PageHeader';
import { EmptyState, ErrorState, LoadingState } from '@/components/common/States';
import { getReportData, getReports } from '@/services';
import { downloadRunWorkbook } from '@/lib/excel';
import { useAsync } from '@/hooks/useAsync';
import { ReportFilters } from './ReportFilters';
import { ReportsTable } from './ReportsTable';

export function ReportsPage() {
  const [filter, setFilter] = useState<ReportFilter>({ search: '', botType: 'all', result: 'all' });
  const [downloadingId, setDownloadingId] = useState<string>();
  const [error, setError] = useState<string>();
  const reports = useAsync(() => getReports(filter), [filter.search, filter.botType, filter.result]);

  const download = async (r: Report) => {
    setDownloadingId(r.id); setError(undefined);
    try { await downloadRunWorkbook(await getReportData(r.id)); }
    catch (e) { setError(e instanceof Error ? e.message : 'Could not generate the report.'); }
    finally { setDownloadingId(undefined); }
  };

  return (
    <>
      <PageHeader title="Reports" description="Past test runs. Download any run as an Excel workbook with Summary, Per-Check and Per-Case sheets." />
      <ReportFilters value={filter} onChange={setFilter} />
      {error && <p role="alert" className="mb-3 rounded-md border border-red-300 bg-red-50 p-3 text-sm text-red-900">{error}</p>}
      {reports.loading && !reports.data && <LoadingState label="Loading reports" />}
      {reports.error && <ErrorState message={reports.error} onRetry={reports.reload} />}
      {reports.data?.length === 0 && <EmptyState title="No reports match" description="Change the search text or filters to see more runs." />}
      {reports.data && reports.data.length > 0 && <ReportsTable reports={reports.data} downloadingId={downloadingId} onDownload={download} />}
    </>
  );
}
