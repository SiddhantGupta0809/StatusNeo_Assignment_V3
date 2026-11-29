import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { Bot } from '@/types';
import { getClassifierSchema, getDatasets, predictRow, schemaUrl } from './classifierService';

const bot = (over: Partial<Bot> = {}): Bot => ({ id: '5', name: 'Adult_LogReg_ML_bot', type: 'classifier', description: 'd', endpointUrl: 'https://engine.test/classify/adult_logreg/predict', ...over });
let fetchMock: ReturnType<typeof vi.fn>;
const use = (body: unknown, status = 200) => { fetchMock = vi.fn().mockResolvedValue({ ok: status < 400, status, json: async () => body }); vi.stubGlobal('fetch', fetchMock); };
const call = () => ({ url: fetchMock.mock.calls[0][0] as string, init: fetchMock.mock.calls[0][1] as RequestInit });

beforeEach(() => { vi.stubEnv('VITE_ENGINE_BASE_URL', 'http://engine.test'); });
afterEach(() => { vi.unstubAllEnvs(); vi.unstubAllGlobals(); });

describe('classifier service', () => {
  it('derives the schema URL from the predict URL (same server and slug)', () => {
    expect(schemaUrl('https://engine.test/classify/adult_gbm/predict')).toBe('https://engine.test/classify/adult_gbm/schema');
    expect(schemaUrl('https://engine.test/classify/adult_gbm/predict/')).toBe('https://engine.test/classify/adult_gbm/schema');
    expect(() => schemaUrl('https://engine.test/chat/x/messages')).toThrow(/does not end with \/predict/);
  });

  it('GETs the schema from the bot endpoint', async () => {
    use({ slug: 'adult_logreg', features: [] });
    await getClassifierSchema(bot());
    expect(call().url).toBe('https://engine.test/classify/adult_logreg/schema');
  });

  it('POSTs { features } to the bot endpoint and returns the prediction', async () => {
    use({ label: '>50K', probability: 0.7, probabilities: { '<=50K': 0.3, '>50K': 0.7 }, modelVersion: 'v', latencyMs: 4 });
    const out = await predictRow(bot(), { age: 37, workclass: null });
    expect(call().url).toBe('https://engine.test/classify/adult_logreg/predict');
    expect(call().init.method).toBe('POST');
    expect(JSON.parse(call().init.body as string)).toEqual({ features: { age: 37, workclass: null } });
    expect(out.label).toBe('>50K');
  });

  it("passes the model's own 422 message through unchanged", async () => {
    use({ detail: 'age 200 is outside the range the model was trained on (17 to 90)' }, 422);
    await expect(predictRow(bot(), { age: 200 })).rejects.toThrow('age 200 is outside the range the model was trained on (17 to 90)');
  });

  it('explains a bot without an endpoint, an unreachable model and an unreadable reply', async () => {
    await expect(predictRow(bot({ endpointUrl: null }), {})).rejects.toThrow(/no endpoint URL/);
    fetchMock = vi.fn().mockRejectedValue(new TypeError('failed'));
    vi.stubGlobal('fetch', fetchMock);
    await expect(predictRow(bot(), {})).rejects.toThrow(/Cannot reach the model at https:\/\/engine.test/);
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok: false, status: 502, json: async () => { throw new Error('html'); } }));
    await expect(predictRow(bot(), {})).rejects.toThrow(/unreadable response \(HTTP 502\)/);
  });

  it('lists the datasets from the Engine', async () => {
    use([{ name: 'adult_scoring', role: 'scoring', rows: 3, sha256: 'x', sensitiveAttributes: ['sex'], columns: [] }]);
    expect((await getDatasets())[0].name).toBe('adult_scoring');
    expect(call().url).toBe('http://engine.test/evals/datasets');
  });
});
