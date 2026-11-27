import { NavLink, Outlet } from 'react-router-dom';
import { PageHeader } from '@/components/common/PageHeader';
import { cn } from '@/lib/cn';

const TABS = [
  { to: 'test-sets', label: '1. Test Sets' },
  { to: 'run', label: '2. Run Configuration' },
  { to: 'results', label: '3. Results & Verdict' },
];

/** Shared frame for the Test Arena: header plus sub-tab navigation; the active section renders in <Outlet/>. */
export function TestArenaLayout() {
  return (
    <>
      <PageHeader title="Test Arena" description="Evaluate a bot against a frozen test set and get a certification verdict." />
      <nav aria-label="Test Arena sections" className="mb-5 flex flex-wrap gap-1 border-b">
        {TABS.map((t) => (
          <NavLink
            key={t.to} to={t.to}
            className={({ isActive }) => cn('-mb-px rounded-t-md border-b-2 px-4 py-2 text-sm font-medium', isActive ? 'border-primary text-primary' : 'border-transparent text-muted-foreground hover:text-foreground')}
          >
            {t.label}
          </NavLink>
        ))}
      </nav>
      <Outlet />
    </>
  );
}
