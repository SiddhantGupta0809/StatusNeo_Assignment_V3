import { useCallback, useEffect, useRef, useState, type DependencyList } from 'react';

export interface AsyncState<T> {
  data: T | undefined;
  loading: boolean;
  error: string | undefined;
  reload: () => void;
  setData: (value: T | undefined) => void;
}

/**
 * Runs an async function (typically a service call) and tracks loading/error state.
 * Re-runs when `deps` change. Ignores results of superseded calls.
 */
export function useAsync<T>(fn: () => Promise<T>, deps: DependencyList, enabled = true): AsyncState<T> {
  const [data, setData] = useState<T | undefined>(undefined);
  const [loading, setLoading] = useState(enabled);
  const [error, setError] = useState<string | undefined>(undefined);
  const [tick, setTick] = useState(0);
  const latest = useRef(0);

  useEffect(() => {
    if (!enabled) { setLoading(false); return; }
    const id = ++latest.current;
    setLoading(true);
    setError(undefined);
    fn().then(
      (value) => { if (id === latest.current) { setData(value); setLoading(false); } },
      (err: unknown) => { if (id === latest.current) { setError(err instanceof Error ? err.message : 'Something went wrong'); setLoading(false); } },
    );
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, tick, enabled]);

  const reload = useCallback(() => setTick((t) => t + 1), []);
  return { data, loading, error, reload, setData };
}
