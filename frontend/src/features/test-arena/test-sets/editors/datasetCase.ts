import type { ClassifierTestCase, DatasetInfo } from '@/types';

/** Choose (or clear) the scoring or the current dataset. The Engine's checksum is stored with the choice, so a later change to the dataset is detected. */
export function chooseDataset(c: ClassifierTestCase, role: 'scoring' | 'current', dataset: DatasetInfo | undefined): ClassifierTestCase {
  if (role === 'current') return { ...c, currentDataset: dataset?.name ?? '', currentChecksum: dataset?.sha256 ?? '' };
  // the audited attributes must be ones the scoring dataset declares
  const declared = new Set(dataset?.sensitiveAttributes ?? []);
  return { ...c, scoringDataset: dataset?.name ?? '', scoringChecksum: dataset?.sha256 ?? '', sensitiveAttributes: c.sensitiveAttributes.filter((a) => declared.has(a)) };
}

/** Tick or untick a sensitive attribute (keeping the dataset's own order). None ticked is allowed: fairness is then not applicable. */
export function toggleAttribute(c: ClassifierTestCase, attribute: string, scoring: DatasetInfo | undefined): ClassifierTestCase {
  const on = new Set(c.sensitiveAttributes);
  if (on.has(attribute)) on.delete(attribute); else on.add(attribute);
  const order = scoring?.sensitiveAttributes ?? [...on];
  return { ...c, sensitiveAttributes: order.filter((a) => on.has(a)) };
}

/** The case is complete when a scoring dataset and a current dataset are chosen. */
export const isComplete = (c: ClassifierTestCase): boolean => Boolean(c.scoringDataset && c.scoringChecksum && c.currentDataset && c.currentChecksum);

/** Names of chosen datasets whose checksum is no longer the one the Engine reports (the file changed, or it no longer exists). */
export function changedDatasets(c: ClassifierTestCase, datasets: DatasetInfo[]): string[] {
  const out: string[] = [];
  for (const [name, checksum] of [[c.scoringDataset, c.scoringChecksum], [c.currentDataset, c.currentChecksum]] as const) {
    if (name && datasets.find((d) => d.name === name)?.sha256 !== checksum) out.push(name);
  }
  return out;
}
