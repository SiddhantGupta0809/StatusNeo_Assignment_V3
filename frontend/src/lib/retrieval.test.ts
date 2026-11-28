import { describe, expect, it } from 'vitest';
import { formatPages, sentToModelIds, snippet } from './retrieval';

describe('retrieval helpers', () => {
  it('finds the chunks that reached the model', () => {
    const ids = sentToModelIds([{ n: 1, chunkId: 7, document: 'D', page: 1, text: 't' }, { n: 2, chunkId: null, document: 'D', page: 2, text: 't' }]);
    expect([...ids]).toEqual([7]);
    expect(sentToModelIds(undefined).size).toBe(0);
  });

  it('formats single pages, page ranges and unknown pages', () => {
    expect(formatPages({ page: 14, pageEnd: 14 })).toBe('p.14');
    expect(formatPages({ page: 14, pageEnd: 15 })).toBe('p.14-15');
    expect(formatPages({ page: 14, pageEnd: null })).toBe('p.14');
    expect(formatPages({ page: null, pageEnd: null })).toBe('p.?');
  });

  it('collapses whitespace and cuts long text with an ellipsis', () => {
    expect(snippet('a  b\n\nc')).toBe('a b c');
    const cut = snippet('word '.repeat(100), 20);
    expect(cut.endsWith('…')).toBe(true);
    expect(cut.length).toBeLessThanOrEqual(21);
  });
});
