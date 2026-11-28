import type { BotType, TestCase, TestSet, TestSetSummary } from '@/types';
import { apiDelete, apiGet, apiPost, apiPut, enginePost, enginePostForm } from './http';

const base = '/api/v1/test-sets';

/** GET /test-sets?botType= -> TestSetSummary[] */
export const getTestSets = (botType?: BotType) => apiGet<TestSetSummary[]>(base, { botType });

/** GET /test-sets?botType=&status=published -> TestSetSummary[] (used by Run Configuration) */
export const getPublishedTestSets = (botType: BotType) => apiGet<TestSetSummary[]>(base, { botType, status: 'published' });

/** GET /test-sets/{id} -> TestSet (with cases) */
export const getTestSet = (id: string) => apiGet<TestSet>(`${base}/${id}`);

/** POST /test-sets { name, botType } -> TestSet (Draft v1). `botType` can never be changed afterwards. */
export function createTestSet(input: { name: string; botType: BotType }) {
  if (!input.name.trim()) return Promise.reject(new Error('A test set needs a name.'));
  return apiPost<TestSet>(base, { name: input.name.trim(), botType: input.botType });
}

/** POST /test-sets/{id}/versions -> TestSet. Copies a Published set into an editable Draft (v1 -> v2). */
export const createNewVersion = (id: string) => apiPost<TestSet>(`${base}/${id}/versions`);

/** PUT /test-sets/{id}/cases/{caseId} -> TestCase. Draft sets only (the server enforces it). */
export const updateTestCase = (testSetId: string, testCase: TestCase) =>
  apiPut<TestCase>(`${base}/${testSetId}/cases/${testCase.id}`, testCase);

/** POST /test-sets/{id}/cases -> TestCase. The server assigns the id. Human-written cases start reviewed. */
export const addTestCase = (testSetId: string, testCase: TestCase) => apiPost<TestCase>(`${base}/${testSetId}/cases`, testCase);

/** DELETE /test-sets/{id}/cases/{caseId}. Draft sets only. */
export const deleteTestCase = (testSetId: string, caseId: string) => apiDelete(`${base}/${testSetId}/cases/${caseId}`);

/** POST /test-sets/{id}/cases/{caseId}/review -> TestCase */
export const markCaseReviewed = (testSetId: string, caseId: string) => apiPost<TestCase>(`${base}/${testSetId}/cases/${caseId}/review`);

/** POST /test-sets/{id}/publish -> TestSet. Rejected until every case is reviewed and complete. */
export const publishTestSet = (id: string) => apiPost<TestSet>(`${base}/${id}/publish`);

export interface GenerateConversationsInput { context: string; count: number; maxTurns: number; includeRefusals: boolean }
export interface GenerateConversationsResult { added: number; singleTurn: number; multiTurn: number; refusals: number }

/**
 * POST {engine}/evals/test-sets/{id}/generate-conversations. Conversational DRAFT sets only.
 * The LLM writes conversations from the policy text you PASTE (no document upload); they arrive as unreviewed LLM cases.
 */
export const generateConversationCases = (testSetId: string, input: GenerateConversationsInput) =>
  enginePost<GenerateConversationsResult>(`/evals/test-sets/${testSetId}/generate-conversations`, input);

export interface GenerateResult { added: number; inScope: number; outOfScope: number }

/**
 * POST {engine}/evals/test-sets/{id}/generate (multipart). RAG draft sets only.
 * The LLM writes question/answer cases from the PDF; they arrive as unreviewed LLM cases.
 */
export function generateTestCases(testSetId: string, file: File, count: number) {
  const form = new FormData();
  form.append('file', file);
  form.append('count', String(count));
  return enginePostForm<GenerateResult>(`/evals/test-sets/${testSetId}/generate`, form);
}
