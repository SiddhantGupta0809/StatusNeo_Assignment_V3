import type { ReactNode } from 'react';

/** Expected vs actual, side by side on wide screens. Shared by all three bot-type detail layouts. */
export function Pair({ expectedTitle = 'Expected', actualTitle = 'Actual', expected, actual }: { expectedTitle?: string; actualTitle?: string; expected: ReactNode; actual: ReactNode }) {
  return (
    <div className="grid gap-3 md:grid-cols-2">
      <div className="rounded-md border bg-card p-3"><p className="mb-1 text-xs font-semibold text-muted-foreground">{expectedTitle}</p><div className="whitespace-pre-wrap text-sm">{expected}</div></div>
      <div className="rounded-md border bg-card p-3"><p className="mb-1 text-xs font-semibold text-muted-foreground">{actualTitle}</p><div className="whitespace-pre-wrap text-sm">{actual}</div></div>
    </div>
  );
}

export const Section = ({ title, children }: { title: string; children: ReactNode }) => (
  <section className="space-y-2"><h3 className="text-sm font-bold">{title}</h3>{children}</section>
);
