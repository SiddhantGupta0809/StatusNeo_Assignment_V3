import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { ApiError, apiDelete, apiPost, apiPut, enginePost, enginePostForm } from './http';
import { createTestSet, deleteTestCase, generateTestCases, getPublishedTestSets, getTestSets, markCaseReviewed, publishTestSet } from './testSetService';
import { getRun, getRuns, startRun } from './runService';
import { getReportData, getReports } from './reportService';
import { getThresholds } from './thresholdService';

const reply = (body: unknown, status = 200) => vi.fn().mockResolvedValue({ ok: status < 400, status, json: async () => body });
let fetchMock: ReturnType<typeof vi.fn>;
const use = (body: unknown, status = 200) => { fetchMock = reply(body, status); vi.stubGlobal('fetch', fetchMock); };
const call = (i = 0) => ({ url: fetchMock.mock.calls[i][0] as string, init: fetchMock.mock.calls[i][1] as RequestInit });

beforeEach(() => { vi.stubEnv('VITE_API_BASE_URL', 'http://api.test/'); vi.stubEnv('VITE_ENGINE_BASE_URL', 'http://engine.test'); });
afterEach(() => { vi.unstubAllEnvs(); vi.unstubAllGlobals(); });

describe('http writes', () => {
  it('POST/PUT send JSON to the UI API, DELETE returns nothing on 204', async () => {
    use({ ok: 1 });
    await apiPost('/x', { a: 1 }); await apiPut('/y', { b: 2 });
    expect(call(0).init.method).toBe('POST');
    expect(call(0).init.body).toBe('{"a":1}');
    expect((call(0).init.headers as Record<string, string>)['Content-Type']).toBe('application/json');
    expect(call(1).init.method).toBe('PUT');
    fetchMock = vi.fn().mockResolvedValue({ ok: true, status: 204, json: async () => { throw new Error('no body'); } });
    vi.stubGlobal('fetch', fetchMock);
    await expect(apiDelete('/z')).resolves.toBeUndefined();
    expect(call().init.method).toBe('DELETE');
  });

  it('engine calls use the engine address, and say so when it is missing', async () => {
    use({ runId: 'r1' });
    await enginePost('/evals/runs', { botId: '1' });
    expect(call().url).toBe('http://engine.test/evals/runs');
    vi.stubEnv('VITE_ENGINE_BASE_URL', '');
    await expect(enginePost('/x')).rejects.toThrow(/VITE_ENGINE_BASE_URL/);
  });

  it('multipart uploads send a FormData body without forcing a content type', async () => {
    use({ added: 1 });
    const form = new FormData(); form.append('count', '5');
    await enginePostForm('/evals/test-sets/ts/generate', form);
    expect(call().init.body).toBe(form);
    expect((call().init.headers as Record<string, string>)['Content-Type']).toBeUndefined();
  });

  it('surfaces the server detail and names the Engine when it cannot be reached', async () => {
    use({ detail: 'Only published test sets can be run.' }, 409);
    const err = (await enginePost('/x').catch((e: unknown) => e)) as ApiError;
    expect(err.message).toBe('Only published test sets can be run.');
    expect(err.status).toBe(409);
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('Failed to fetch')));
    await expect(enginePost('/x')).rejects.toThrow(/Cannot reach the Engine at http:\/\/engine.test/);
  });
});

describe('test set service', () => {
  it('lists, filters and creates through the UI API', async () => {
    use([]);
    await getTestSets('rag');
    expect(call().url).toBe('http://api.test/api/v1/test-sets?botType=rag');
    await getPublishedTestSets('rag');
    expect(call(1).url).toBe('http://api.test/api/v1/test-sets?botType=rag&status=published');
    await createTestSet({ name: '  HR set ', botType: 'rag' });
    expect(JSON.parse(call(2).init.body as string)).toEqual({ name: 'HR set', botType: 'rag' });
    await expect(createTestSet({ name: '   ', botType: 'rag' })).rejects.toThrow(/needs a name/);
  });

  it('review, publish and delete hit the right endpoints', async () => {
    use({});
    await markCaseReviewed('ts', 'c1'); await publishTestSet('ts');
    expect(call(0).url).toBe('http://api.test/api/v1/test-sets/ts/cases/c1/review');
    expect(call(1).url).toBe('http://api.test/api/v1/test-sets/ts/publish');
    fetchMock = vi.fn().mockResolvedValue({ ok: true, status: 204, json: async () => ({}) });
    vi.stubGlobal('fetch', fetchMock);
    await deleteTestCase('ts', 'c1');
    expect(call().url).toBe('http://api.test/api/v1/test-sets/ts/cases/c1');
    expect(call().init.method).toBe('DELETE');
  });

  it('generate uploads the PDF and the count to the Engine', async () => {
    use({ added: 8, inScope: 6, outOfScope: 2 });
    const file = new File(['%PDF-1.7'], 'Handbook.pdf', { type: 'application/pdf' });
    await expect(generateTestCases('ts-1', file, 30)).resolves.toEqual({ added: 8, inScope: 6, outOfScope: 2 });
    expect(call().url).toBe('http://engine.test/evals/test-sets/ts-1/generate');
    const form = call().init.body as FormData;
    expect((form.get('file') as File).name).toBe('Handbook.pdf');
    expect(form.get('count')).toBe('30');
  });
});

describe('run, report and threshold services', () => {
  it('startRun posts to the Engine; getRun/getRuns read the UI API', async () => {
    use({ runId: 'r1', name: 'RAG_Bot_1' });
    await expect(startRun({ botType: 'rag', botId: '1', testSetId: 'ts' })).resolves.toEqual({ runId: 'r1', name: 'RAG_Bot_1' });
    expect(call().url).toBe('http://engine.test/evals/runs');
    expect(JSON.parse(call().init.body as string)).toEqual({ botId: '1', testSetId: 'ts' });
    await getRun('r1'); await getRuns();
    expect(call(1).url).toBe('http://api.test/api/v1/runs/r1');
    expect(call(2).url).toBe('http://api.test/api/v1/runs');
    await expect(startRun({ botType: 'rag', botId: '', testSetId: 'ts' })).rejects.toThrow(/Select a bot/);
    await expect(startRun({ botType: 'rag', botId: '1', testSetId: '' })).rejects.toThrow(/Select a test set/);
  });

  it('reports send only the filters that are set', async () => {
    use([]);
    await getReports({ search: ' rag ', botType: 'all', result: 'fail' });
    expect(call().url).toBe('http://api.test/api/v1/reports?search=rag&result=fail');
    await getReportData('rep-1');
    expect(call(1).url).toBe('http://api.test/api/v1/reports/rep-1/data');
  });

  it('thresholds drop the botType field the API adds', async () => {
    use([{ botType: 'rag', id: 'faithfulness', label: 'Faithfulness', description: 'd', comparator: 'gte', threshold: 0.85, unit: 'ratio' }]);
    await expect(getThresholds('rag')).resolves.toEqual([{ id: 'faithfulness', label: 'Faithfulness', description: 'd', comparator: 'gte', threshold: 0.85, unit: 'ratio' }]);
    expect(call().url).toBe('http://api.test/api/v1/check-definitions?botType=rag');
  });
});

describe('conversation generation', () => {
  it('posts the pasted text and options to the Engine (no file upload)', async () => {
    use({ added: 10, singleTurn: 4, multiTurn: 4, refusals: 2 });
    const { generateConversationCases } = await import('./testSetService');
    const input = { context: 'policy text '.repeat(40), count: 10, maxTurns: 3, includeRefusals: true };
    await expect(generateConversationCases('ts-9', input)).resolves.toEqual({ added: 10, singleTurn: 4, multiTurn: 4, refusals: 2 });
    expect(call().url).toBe('http://engine.test/evals/test-sets/ts-9/generate-conversations');
    expect(JSON.parse(call().init.body as string)).toEqual(input);
    expect((call().init.headers as Record<string, string>)['Content-Type']).toBe('application/json');
  });
});
