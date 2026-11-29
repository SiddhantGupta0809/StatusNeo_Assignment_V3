import type { BotType, CheckResult } from '@/types';
import { BOT_TYPE_META } from '@/config/botTypes';

const pad = (n: number) => String(n).padStart(2, '0');

/** Report/run name: botType_BotName_YYYYMMDD_HHMMSS (e.g. RAG_PolicyBot_20261127_143000). */
export function formatRunName(botType: BotType, botName: string, date: Date): string {
  const d = `${date.getFullYear()}${pad(date.getMonth() + 1)}${pad(date.getDate())}`;
  const t = `${pad(date.getHours())}${pad(date.getMinutes())}${pad(date.getSeconds())}`;
  return `${BOT_TYPE_META[botType].short.toUpperCase()}_${botName.replace(/\s+/g, '')}_${d}_${t}`;
}

export const formatMs = (ms: number): string => `${Math.round(ms).toLocaleString('en-IN')} ms`;
/** Latency is always "p50 / p95". The app never shows an average. */
export const formatLatency = (l: { p50: number; p95: number }): string => `${formatMs(l.p50)} / ${formatMs(l.p95)}`;

export const formatPercent = (ratio: number): string => `${(ratio * 100).toFixed(1)}%`;

/** A plain value such as an ECE, a PSI or a fairness ratio: 3 decimals. */
export const formatNumber = (value: number): string => value.toFixed(3);

function formatValue(value: number, unit: CheckResult['unit']): string {
  return unit === 'ms' ? formatMs(value) : unit === 'number' ? formatNumber(value) : formatPercent(value);
}

export function formatScore(value: number | null, unit: CheckResult['unit']): string {
  if (value === null) return 'N/A'; // never shown as 0
  return formatValue(value, unit);
}

export function formatThreshold(c: Pick<CheckResult, 'comparator' | 'threshold' | 'unit'>): string {
  const symbol = c.comparator === 'gte' ? '≥' : '≤';
  return `${symbol} ${formatValue(c.threshold, c.unit)}`;
}

/** "95% CI 0.896 to 0.910" for a classifier check; "—" when the check has no interval. */
export function formatInterval(ci: CheckResult['ci'], unit: CheckResult['unit']): string {
  return ci ? `${formatValue(ci.lower, unit)} to ${formatValue(ci.upper, unit)}` : '—';
}

/** "Document, page 4" (just "Document" when the source has no page number). */
export const formatCitation = (c: { document: string; page: number }): string => (c.page > 0 ? `${c.document}, page ${c.page}` : c.document);

export const formatDateTime = (iso: string): string =>
  new Date(iso).toLocaleString('en-IN', { dateStyle: 'medium', timeStyle: 'short' });

/** Case ids are UUIDs: show the first 8 characters (the full id is in the tooltip). */
export const shortId = (id: string): string => (id.length > 12 ? id.slice(0, 8) : id);

/** First 12 chars of a hash, e.g. "9f2c4e7a1b3d…". */
export const shortHash = (hash: string): string => (hash ? `${hash.slice(0, 12)}…` : '—'); // a draft has no checksum yet
