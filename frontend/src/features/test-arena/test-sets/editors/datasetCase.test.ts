import { describe, expect, it } from 'vitest';
import type { ClassifierTestCase, DatasetInfo } from '@/types';
import { changedDatasets, chooseDataset, isComplete, toggleAttribute } from './datasetCase';

const info = (name: string, role: DatasetInfo['role'], sha: string, attrs: string[] = []): DatasetInfo =>
  ({ name, role, rows: 10, sha256: sha, labelled: role === 'scoring', description: '', source: '', sensitiveAttributes: attrs, columns: [] });
const scoring = info('adult_scoring', 'scoring', 'a'.repeat(64), ['sex', 'race']);
const noAttrs = info('other_scoring', 'scoring', 'c'.repeat(64));
const shifted = info('adult_current_shifted', 'current', 'b'.repeat(64));
const blank: ClassifierTestCase = { id: 'c', origin: 'human', reviewed: true, botType: 'classifier', scoringDataset: '', scoringChecksum: '', currentDataset: '', currentChecksum: '', sensitiveAttributes: [] };

describe('dataset case helpers', () => {
  it('stores the dataset name and the Engine checksum together', () => {
    const c = chooseDataset(chooseDataset(blank, 'scoring', scoring), 'current', shifted);
    expect(c).toMatchObject({ scoringDataset: 'adult_scoring', scoringChecksum: 'a'.repeat(64), currentDataset: 'adult_current_shifted', currentChecksum: 'b'.repeat(64) });
  });

  it('is complete only with both datasets chosen; no sensitive attribute is allowed', () => {
    expect(isComplete(blank)).toBe(false);
    expect(isComplete(chooseDataset(blank, 'scoring', scoring))).toBe(false);
    expect(isComplete(chooseDataset(chooseDataset(blank, 'scoring', scoring), 'current', shifted))).toBe(true);
  });

  it('ticks and unticks attributes in the dataset order, none allowed', () => {
    let c = chooseDataset(blank, 'scoring', scoring);
    c = toggleAttribute(c, 'race', scoring);
    c = toggleAttribute(c, 'sex', scoring);
    expect(c.sensitiveAttributes).toEqual(['sex', 'race']);
    c = toggleAttribute(toggleAttribute(c, 'sex', scoring), 'race', scoring);
    expect(c.sensitiveAttributes).toEqual([]);
  });

  it('drops attributes the newly chosen scoring dataset does not declare', () => {
    const c = toggleAttribute(chooseDataset(blank, 'scoring', scoring), 'sex', scoring);
    expect(chooseDataset(c, 'scoring', noAttrs).sensitiveAttributes).toEqual([]);
    expect(chooseDataset(c, 'scoring', undefined)).toMatchObject({ scoringDataset: '', scoringChecksum: '', sensitiveAttributes: [] });
  });

  it('detects a dataset whose checksum changed or that no longer exists', () => {
    const c = chooseDataset(chooseDataset(blank, 'scoring', scoring), 'current', shifted);
    expect(changedDatasets(c, [scoring, shifted])).toEqual([]);
    expect(changedDatasets(c, [{ ...scoring, sha256: 'z' }, shifted])).toEqual(['adult_scoring']);
    expect(changedDatasets(c, [scoring])).toEqual(['adult_current_shifted']);
    expect(changedDatasets(blank, [])).toEqual([]);
  });
});
