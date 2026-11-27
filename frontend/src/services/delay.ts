/** Simulated network latency so loading states are exercised. Remove when real calls are wired in. */
export const delay = (ms = 350): Promise<void> =>
  new Promise((resolve) => setTimeout(resolve, ms + Math.random() * 250));

/** Return a deep copy so callers can never mutate the mock "database" by accident. */
export const clone = <T>(value: T): T => structuredClone(value);
