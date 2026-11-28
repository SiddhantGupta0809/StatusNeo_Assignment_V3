import { useState } from 'react';
import { NavLink, Outlet } from 'react-router-dom';
import { BarChart3, FileSpreadsheet, FlaskConical, Menu, MessageSquare, ShieldCheck, X } from 'lucide-react';
import { cn } from '@/lib/cn';

const NAV = [
  { to: '/playground', label: 'Playground', Icon: MessageSquare },
  { to: '/test-arena', label: 'Test Arena', Icon: FlaskConical },
  { to: '/reports', label: 'Reports', Icon: FileSpreadsheet },
];

/** Top-level layout: fixed sidebar on desktop, slide-down menu on mobile. */
export function AppShell() {
  const [open, setOpen] = useState(false);
  const nav = (
    <nav aria-label="Main" className="flex flex-col gap-1 p-3">
      {NAV.map(({ to, label, Icon }) => (
        <NavLink
          key={to} to={to} onClick={() => setOpen(false)}
          className={({ isActive }) => cn('flex items-center gap-3 rounded-md px-3 py-2.5 text-sm font-medium text-slate-200 hover:bg-white/10', isActive && 'bg-white/15 text-white')}
        >
          <Icon className="h-4 w-4" aria-hidden />{label}
        </NavLink>
      ))}
    </nav>
  );
  return (
    <div className="min-h-screen md:flex">
      <a href="#main" className="sr-only focus:not-sr-only focus:absolute focus:z-50 focus:bg-white focus:p-2">Skip to content</a>
      <aside className="hidden w-60 shrink-0 bg-sidebar text-white md:block">
        <div className="flex items-center gap-2 px-5 py-5"><ShieldCheck className="h-6 w-6 text-teal-300" aria-hidden /><span className="font-bold">AI Audit App</span></div>
        {nav}
        <p className="px-5 pt-6 text-xs text-slate-300">Playground chat replies are still mocked.</p>
      </aside>
      <header className="flex items-center justify-between bg-sidebar px-4 py-3 text-white md:hidden">
        <span className="flex items-center gap-2 font-bold"><BarChart3 className="h-5 w-5 text-teal-300" aria-hidden />AI Audit App</span>
        <button onClick={() => setOpen((o) => !o)} aria-expanded={open} aria-label="Toggle menu" className="rounded p-1.5 hover:bg-white/10">
          {open ? <X className="h-5 w-5" /> : <Menu className="h-5 w-5" />}
        </button>
      </header>
      {open && <div className="bg-sidebar md:hidden">{nav}</div>}
      <main id="main" className="min-w-0 flex-1 p-4 md:p-8"><Outlet /></main>
    </div>
  );
}
