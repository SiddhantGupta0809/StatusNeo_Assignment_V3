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

import { formatInterval, formatNumber, formatScore, formatThreshold } from './format';

describe('the number unit (ECE, PSI, fairness ratios)', () => {
  it('shows 3 decimals while ratio keeps showing percentages', () => {
    expect(formatNumber(0.0214)).toBe('0.021');
    expect(formatScore(0.311, 'number')).toBe('0.311');
    expect(formatScore(0.903, 'ratio')).toBe('90.3%');
    expect(formatThreshold({ comparator: 'gte', threshold: 0.8, unit: 'number' })).toBe('≥ 0.800');
    expect(formatThreshold({ comparator: 'lte', threshold: 0.25, unit: 'number' })).toBe('≤ 0.250');
    expect(formatThreshold({ comparator: 'gte', threshold: 0.85, unit: 'ratio' })).toBe('≥ 85.0%');
  });
  it('never shows a missing value as 0', () => {
    expect(formatScore(null, 'number')).toBe('N/A');
    expect(formatScore(null, 'ratio')).toBe('N/A');
  });
  it('formats an interval in the check unit, and a dash when there is none', () => {
    expect(formatInterval({ lower: 0.898, upper: 0.908 }, 'ratio')).toBe('89.8% to 90.8%');
    expect(formatInterval({ lower: 0.006, upper: 0.014 }, 'number')).toBe('0.006 to 0.014');
    expect(formatInterval(null, 'number')).toBe('—');
    expect(formatInterval(undefined, 'ratio')).toBe('—');
  });
});
