import type { Bot, ClassifierPrediction, ClassifierSchema, DatasetInfo } from '@/types';
import { engineGet } from './http';

const TIMEOUT_MS = 30_000;

/** `https://host/classify/<slug>/predict` -> `https://host/classify/<slug>/schema` (same server, same slug). */
export function schemaUrl(predictUrl: string): string {
  const trimmed = predictUrl.trim().replace(/\/+$/, '');
  if (!trimmed.endsWith('/predict')) throw new Error('This bot\'s endpoint URL does not end with /predict, so its schema cannot be found.');
  return `${trimmed.slice(0, -'/predict'.length)}/schema`;
}

const endpoint = (bot: Bot): string => {
  const url = bot.endpointUrl?.trim();
  if (!url) throw new Error(`${bot.name} has no endpoint URL yet. Set it in the bot registry first.`);
  return url;
};

async function callJson<T>(url: string, init: RequestInit = {}): Promise<T> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), TIMEOUT_MS);
  let response: Response;
  try {
    response = await fetch(url, { ...init, signal: controller.signal, headers: { Accept: 'application/json', ...(init.body ? { 'Content-Type': 'application/json' } : {}) } });
  } catch (e) {
    throw new Error(e instanceof DOMException && e.name === 'AbortError' ? 'The model took too long to answer.' : `Cannot reach the model at ${new URL(url).origin}. Check that it is running and that this site's address is in ALLOWED_ORIGINS.`);
  } finally {
    clearTimeout(timer);
  }
  let body: unknown;
  try { body = await response.json(); } catch { throw new Error(`The model returned an unreadable response (HTTP ${response.status}).`); }
  if (!response.ok) {
    const detail = (body as { detail?: unknown } | null)?.detail;
    // a 422 detail is the model's own validation message ("age 200 is outside the range ..."): show it as it is
    throw new Error(typeof detail === 'string' ? detail : `The model returned an error (HTTP ${response.status}).`);
  }
  return body as T;
}

/** GET {bot endpoint with /predict -> /schema}: the features, labels, threshold, sensitive attributes and model card. */
export const getClassifierSchema = async (bot: Bot) => callJson<ClassifierSchema>(schemaUrl(endpoint(bot)));

/** POST {bot.endpointUrl} { features } -> ClassifierPrediction. A 422 message from the model is passed through. */
export const predictRow = async (bot: Bot, features: Record<string, string | number | null>) =>
  callJson<ClassifierPrediction>(endpoint(bot), { method: 'POST', body: JSON.stringify({ features }) });

/** GET {engine}/evals/datasets -> the datasets a classifier audit can use (with their checksums). */
export const getDatasets = () => engineGet<DatasetInfo[]>('/evals/datasets');
