import type { HTMLAttributes } from 'react';
import { cn } from '@/lib/cn';

export type Tone = 'green' | 'red' | 'grey' | 'amber' | 'blue' | 'purple';

// All pairs are dark-on-light and meet WCAG AA (>= 4.5:1).
const tones: Record<Tone, string> = {
  green: 'bg-green-100 text-green-900 border-green-300',
  red: 'bg-red-100 text-red-900 border-red-300',
  grey: 'bg-slate-100 text-slate-800 border-slate-300',
  amber: 'bg-amber-100 text-amber-900 border-amber-400',
  blue: 'bg-blue-100 text-blue-900 border-blue-300',
  purple: 'bg-purple-100 text-purple-900 border-purple-300',
};

export function Badge({ tone = 'grey', className, ...rest }: HTMLAttributes<HTMLSpanElement> & { tone?: Tone }) {
  return <span {...rest} className={cn('inline-flex items-center gap-1 whitespace-nowrap rounded-full border px-2 py-0.5 text-xs font-semibold', tones[tone], className)} />;
}
