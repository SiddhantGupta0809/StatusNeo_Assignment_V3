import { describe, expect, it } from 'vitest';
import type { FairnessAttribute, ReliabilityBin } from '@/types';
import { decidedByText, groupFlags, readingTone, reliabilityPoints } from './mlFormat';

describe('ML report formatting', () => {
  it('says which value decided the verdict', () => {
    expect(decidedByText({ decidedBy: 'lower', status: 'pass' })).toBe('lower bound');
    expect(decidedByText({ decidedBy: 'upper', status: 'fail' })).toBe('upper bound');
    expect(decidedByText({ decidedBy: 'point', status: 'fail' })).toBe('value');
    expect(decidedByText({ decidedBy: 'point', status: 'not_applicable' })).toBe('—');
    expect(decidedByText({ decidedBy: 'point', status: 'error' })).toBe('—');
  });

  it('colours the drift readings', () => {
    expect([readingTone('stable'), readingTone('moderate'), readingTone('significant')]).toEqual(['green', 'amber', 'red']);
  });

  it('flags the lowest and highest group, ignoring groups too small to assess', () => {
    const attr: FairnessAttribute = { attribute: 'sex', ratio: null, gap: null, groups: [
      { group: 'F', rows: 100, positives: 40, assessed: true, selectionRate: 0.1, tpr: 0.5 },
      { group: 'M', rows: 100, positives: 40, assessed: true, selectionRate: 0.3, tpr: 0.8 },
      { group: 'X', rows: 5, positives: 1, assessed: false, selectionRate: null, tpr: null },
    ] };
    expect(groupFlags(attr)).toEqual({ F: ['lowest selection rate', 'lowest TPR'], M: ['highest selection rate', 'highest TPR'] });
    expect(groupFlags({ ...attr, groups: [attr.groups[0]] })).toEqual({});
  });

  it('places reliability points: diagonal = calibrated, bigger bins get bigger points, empty bins are skipped', () => {
    const bins: ReliabilityBin[] = [
      { lower: 0, upper: 0.1, count: 0, meanPredicted: null, observedRate: null },
      { lower: 0.4, upper: 0.5, count: 100, meanPredicted: 0.5, observedRate: 0.5 },
      { lower: 0.9, upper: 1, count: 25, meanPredicted: 1, observedRate: 0 },
    ];
    const pts = reliabilityPoints(bins, 300, 20);
    expect(pts).toHaveLength(2);
    expect(pts[0]).toMatchObject({ x: 150, y: 150, count: 100 }); // on the diagonal, in the middle
    expect(pts[1].x).toBe(280); expect(pts[1].y).toBe(280); // predicted 100%, observed 0%: bottom right
    expect(pts[0].r).toBeGreaterThan(pts[1].r);
    expect(pts[0].label).toContain('Predicted 50.0%, observed 50.0% (100 rows)');
  });
});
