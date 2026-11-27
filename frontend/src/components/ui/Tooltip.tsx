import { useId, type ReactNode } from 'react';

/**
 * Shows `content` on hover or keyboard focus. Wraps the trigger in a focusable span so it still
 * works when the child is a disabled button (disabled buttons never receive focus/hover events).
 */
export function Tooltip({ content, children, disabled }: { content: string; children: ReactNode; disabled?: boolean }) {
  const id = useId();
  if (disabled) return <>{children}</>;
  return (
    <span className="group relative inline-flex" tabIndex={0} aria-describedby={id}>
      {children}
      <span id={id} role="tooltip" className="pointer-events-none absolute bottom-full left-1/2 z-30 mb-2 hidden w-max max-w-xs -translate-x-1/2 rounded-md bg-slate-900 px-2.5 py-1.5 text-xs text-white shadow-lg group-hover:block group-focus:block">
        {content}
      </span>
    </span>
  );
}
