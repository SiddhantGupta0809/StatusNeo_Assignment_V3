import { Search } from 'lucide-react';
import { BOT_TYPES, type ReportFilter } from '@/types';
import { BOT_TYPE_META } from '@/config/botTypes';
import { Select } from '@/components/ui/Select';

export function ReportFilters({ value, onChange }: { value: ReportFilter; onChange: (v: ReportFilter) => void }) {
  return (
    <div className="mb-4 flex flex-wrap items-end gap-4">
      <div className="flex min-w-[16rem] flex-col gap-1">
        <label htmlFor="report-search" className="text-xs font-semibold text-muted-foreground">Search by name</label>
        <div className="relative">
          <Search className="pointer-events-none absolute left-3 top-3 h-4 w-4 text-muted-foreground" aria-hidden />
          <input id="report-search" type="search" value={value.search ?? ''} onChange={(e) => onChange({ ...value, search: e.target.value })} placeholder="e.g. PolicyBot" className="h-10 w-full rounded-md border bg-card pl-9 pr-3 text-sm" />
        </div>
      </div>
      <Select label="Bot type" value={value.botType === 'all' ? '' : value.botType ?? ''} onChange={(v) => onChange({ ...value, botType: (v || 'all') as ReportFilter['botType'] })} placeholder="All bot types" options={BOT_TYPES.map((t) => ({ value: t, label: BOT_TYPE_META[t].label }))} />
      <Select label="Result" value={value.result === 'all' ? '' : value.result ?? ''} onChange={(v) => onChange({ ...value, result: (v || 'all') as ReportFilter['result'] })} placeholder="All results" options={[{ value: 'pass', label: 'Pass' }, { value: 'fail', label: 'Fail' }]} />
    </div>
  );
}
