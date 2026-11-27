import { useEffect, useRef, type ReactNode } from 'react';
import { X } from 'lucide-react';

interface Props { open: boolean; title: string; onClose: () => void; children: ReactNode }

/** Right-hand slide-over. Esc closes, focus moves in on open and returns to the trigger on close. */
export function Drawer({ open, title, onClose, children }: Props) {
  const closeRef = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (!open) return;
    const previous = document.activeElement as HTMLElement | null;
    closeRef.current?.focus();
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && onClose();
    document.addEventListener('keydown', onKey);
    return () => { document.removeEventListener('keydown', onKey); previous?.focus?.(); };
  }, [open, onClose]);

  if (!open) return null;
  return (
    <div className="fixed inset-0 z-40 flex justify-end">
      <div className="absolute inset-0 bg-slate-900/50" onClick={onClose} aria-hidden />
      <aside role="dialog" aria-modal="true" aria-label={title} className="relative flex h-full w-full max-w-3xl flex-col bg-card shadow-2xl">
        <header className="flex items-center justify-between gap-2 border-b px-5 py-3">
          <h2 className="text-base font-semibold">{title}</h2>
          <button ref={closeRef} onClick={onClose} aria-label="Close details" className="rounded-md p-1.5 hover:bg-muted"><X className="h-5 w-5" aria-hidden /></button>
        </header>
        <div className="flex-1 overflow-y-auto p-5">{children}</div>
      </aside>
    </div>
  );
}
