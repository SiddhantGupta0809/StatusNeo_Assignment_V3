import type { HTMLAttributes } from 'react';
import { cn } from '@/lib/cn';

export const Card = ({ className, ...p }: HTMLAttributes<HTMLDivElement>) => (
  <div {...p} className={cn('rounded-lg border bg-card shadow-sm', className)} />
);
export const CardHeader = ({ className, ...p }: HTMLAttributes<HTMLDivElement>) => (
  <div {...p} className={cn('flex flex-wrap items-center justify-between gap-2 border-b px-4 py-3', className)} />
);
export const CardTitle = ({ className, ...p }: HTMLAttributes<HTMLHeadingElement>) => (
  <h2 {...p} className={cn('text-sm font-semibold', className)} />
);
export const CardContent = ({ className, ...p }: HTMLAttributes<HTMLDivElement>) => (
  <div {...p} className={cn('p-4', className)} />
);
