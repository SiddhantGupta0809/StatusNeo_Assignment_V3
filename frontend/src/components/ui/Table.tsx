import type { HTMLAttributes, TdHTMLAttributes, ThHTMLAttributes } from 'react';
import { cn } from '@/lib/cn';

export const TableWrap = ({ className, ...p }: HTMLAttributes<HTMLDivElement>) => (
  <div {...p} className={cn('w-full overflow-x-auto', className)} />
);
export const Table = ({ className, ...p }: HTMLAttributes<HTMLTableElement>) => (
  <table {...p} className={cn('w-full border-collapse text-left text-sm', className)} />
);
export const Th = ({ className, ...p }: ThHTMLAttributes<HTMLTableCellElement>) => (
  <th {...p} scope="col" className={cn('whitespace-nowrap border-b bg-muted px-3 py-2 text-xs font-semibold uppercase tracking-wide text-muted-foreground', className)} />
);
export const Td = ({ className, ...p }: TdHTMLAttributes<HTMLTableCellElement>) => (
  <td {...p} className={cn('border-b px-3 py-2 align-top', className)} />
);
