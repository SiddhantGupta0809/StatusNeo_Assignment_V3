import type { BotType } from './bot';

export type ReportResult = 'pass' | 'fail';

export interface Report {
  id: string;
  /** botType_BotName_YYYYMMDD_HHMMSS */
  name: string;
  botType: BotType;
  botName: string;
  result: ReportResult;
  runId: string;
  createdAt: string;
}

export interface ReportFilter {
  search?: string;
  botType?: BotType | 'all';
  result?: ReportResult | 'all';
}
