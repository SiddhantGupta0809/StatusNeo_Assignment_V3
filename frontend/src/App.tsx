import { Navigate, Route, Routes } from 'react-router-dom';
import { AppShell } from '@/components/layout/AppShell';
import { PlaygroundPage } from '@/features/playground/PlaygroundPage';
import { TestArenaLayout } from '@/features/test-arena/TestArenaLayout';
import { TestSetsPage } from '@/features/test-arena/test-sets/TestSetsPage';
import { TestSetDetailPage } from '@/features/test-arena/test-sets/TestSetDetailPage';
import { RunConfigPage } from '@/features/test-arena/run-config/RunConfigPage';
import { ResultsPage } from '@/features/test-arena/results/ResultsPage';
import { ReportsPage } from '@/features/reports/ReportsPage';

/** Route table. One top-level route per tab; Test Arena nests its three sub-sections. */
export default function App() {
  return (
    <Routes>
      <Route element={<AppShell />}>
        <Route index element={<Navigate to="/playground" replace />} />
        <Route path="playground" element={<PlaygroundPage />} />
        <Route path="test-arena" element={<TestArenaLayout />}>
          <Route index element={<Navigate to="test-sets" replace />} />
          <Route path="test-sets" element={<TestSetsPage />} />
          <Route path="test-sets/:testSetId" element={<TestSetDetailPage />} />
          <Route path="run" element={<RunConfigPage />} />
          <Route path="results" element={<ResultsPage />} />
          <Route path="results/:runId" element={<ResultsPage />} />
        </Route>
        <Route path="reports" element={<ReportsPage />} />
        <Route path="*" element={<Navigate to="/playground" replace />} />
      </Route>
    </Routes>
  );
}
