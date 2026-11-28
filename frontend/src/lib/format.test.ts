import { describe, expect, it } from 'vitest';
import { formatLatency } from './format';

describe('formatLatency', () => {
  it('is always "p50 / p95"', () => {
    expect(formatLatency({ p50: 700, p95: 900 })).toBe('700 ms / 900 ms');
    expect(formatLatency({ p50: 1200, p95: 30000 })).toBe('1,200 ms / 30,000 ms');
  });
  it('has no average anywhere', () => {
    expect(Object.keys({ p50: 1, p95: 2 })).toEqual(['p50', 'p95']);
    expect(formatLatency({ p50: 1, p95: 2 }).toLowerCase()).not.toMatch(/avg|average|mean/);
  });
});

import { formatCitation } from './format';

describe('formatCitation', () => {
  it('shows the page only when there is one', () => {
    expect(formatCitation({ document: 'Customer Compensation Policy', page: 4 })).toBe('Customer Compensation Policy, page 4');
    expect(formatCitation({ document: 'Code of Commitment', page: 0 })).toBe('Code of Commitment');
  });
});
