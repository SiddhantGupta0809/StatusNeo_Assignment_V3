import type { BotType, TestCase, TestSet, TestSetSummary } from '@/types';
import { delay, clone } from './delay';
import { getDb, refreshSummary } from './mock/store';

const toSummary = ({ cases: _cases, ...summary }: TestSet): TestSetSummary => summary;

function find(id: string): TestSet {
  const ts = getDb().testSets.find((t) => t.id === id);
  if (!ts) throw new Error(`Test set ${id} not found`);
  return ts;
}

/** Locked sets reject every mutation. The UI also hides the controls; the service is the last line of defence. */
function assertEditable(ts: TestSet): void {
  if (ts.status === 'published') throw new Error('This test set is published and locked. Create a new version to make changes.');
}

/** GET /test-sets?botType={botType} -> TestSetSummary[] */
export async function getTestSets(botType?: BotType): Promise<TestSetSummary[]> {
  await delay();
  return clone(getDb().testSets.filter((t) => !botType || t.botType === botType).map(toSummary));
}

/** GET /test-sets?botType={botType}&status=published -> TestSetSummary[] (used by Run Configuration) */
export async function getPublishedTestSets(botType: BotType): Promise<TestSetSummary[]> {
  const all = await getTestSets(botType);
  return all.filter((t) => t.status === 'published');
}

/** GET /test-sets/{id} -> TestSet (with cases) */
export async function getTestSet(id: string): Promise<TestSet> {
  await delay(250);
  return clone(find(id));
}

/** POST /test-sets { name, botType } -> TestSet (Draft v1). `botType` can never be changed afterwards. */
export async function createTestSet(input: { name: string; botType: BotType }): Promise<TestSet> {
  await delay(300);
  if (!input.name.trim()) throw new Error('A test set needs a name.');
  const ts: TestSet = {
    id: `ts-${input.botType}-${Date.now()}`, name: input.name.trim(), botType: input.botType, version: 1, status: 'draft',
    checksum: '', caseCount: 0, reviewedCount: 0, updatedAt: '', cases: [],
  };
  refreshSummary(ts);
  getDb().testSets.unshift(ts);
  return clone(ts);
}

/** POST /test-sets/{id}/versions -> TestSet. Copies a Published set into an editable Draft (v1 -> v2), same bot type. */
export async function createNewVersion(id: string): Promise<TestSet> {
  await delay(400);
  const source = find(id);
  if (source.status !== 'published') throw new Error('Only a published test set can be versioned.');
  const db = getDb();
  const latest = Math.max(...db.testSets.filter((t) => t.name === source.name && t.botType === source.botType).map((t) => t.version));
  if (db.testSets.some((t) => t.name === source.name && t.botType === source.botType && t.version === latest && t.status === 'draft'))
    throw new Error(`A draft of "${source.name}" already exists.`);
  const draft: TestSet = { ...clone(source), id: `${source.id}-v${latest + 1}`, version: latest + 1, status: 'draft' };
  refreshSummary(draft);
  db.testSets.unshift(draft);
  return clone(draft);
}

/** PUT /test-sets/{id}/cases/{caseId} -> TestCase. Draft sets only. */
export async function updateTestCase(testSetId: string, testCase: TestCase): Promise<TestCase> {
  await delay(250);
  const ts = find(testSetId);
  assertEditable(ts);
  if (testCase.botType !== ts.botType) throw new Error('A test case must match the bot type of its test set.');
  const i = ts.cases.findIndex((c) => c.id === testCase.id);
  if (i < 0) throw new Error(`Case ${testCase.id} not found`);
  ts.cases[i] = clone(testCase);
  refreshSummary(ts);
  return clone(ts.cases[i]);
}

/** POST /test-sets/{id}/cases -> TestCase. Draft sets only. Human-written cases start reviewed. */
export async function addTestCase(testSetId: string, testCase: TestCase): Promise<TestCase> {
  await delay(250);
  const ts = find(testSetId);
  assertEditable(ts);
  if (testCase.botType !== ts.botType) throw new Error('A test case must match the bot type of its test set.');
  ts.cases.push(clone(testCase));
  refreshSummary(ts);
  return clone(testCase);
}

/** POST /test-sets/{id}/cases/{caseId}/review -> TestCase. Draft sets only. */
export async function markCaseReviewed(testSetId: string, caseId: string): Promise<TestCase> {
  await delay(200);
  const ts = find(testSetId);
  assertEditable(ts);
  const c = ts.cases.find((x) => x.id === caseId);
  if (!c) throw new Error(`Case ${caseId} not found`);
  c.reviewed = true;
  refreshSummary(ts);
  return clone(c);
}

/** POST /test-sets/{id}/publish -> TestSet. Rejected until every case is reviewed. */
export async function publishTestSet(id: string): Promise<TestSet> {
  await delay(500);
  const ts = find(id);
  assertEditable(ts);
  const pending = ts.cases.filter((c) => !c.reviewed).length;
  if (pending > 0) throw new Error(`${pending} case${pending === 1 ? '' : 's'} still need review.`);
  if (ts.cases.length === 0) throw new Error('Add at least one case before publishing.');
  ts.status = 'published';
  refreshSummary(ts);
  return clone(ts);
}
