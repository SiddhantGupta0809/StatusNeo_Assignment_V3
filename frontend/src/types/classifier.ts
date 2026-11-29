import type { ClassMetrics, ConfusionMatrix } from './run';

// ---- A tabular classifier endpoint (GET .../schema, POST .../predict)
interface FeatureBase { name: string; nullable: boolean }
export interface NumericFeature extends FeatureBase { type: 'numeric'; min: number; max: number; integer: boolean; example: number | null }
export interface CategoricalFeature extends FeatureBase { type: 'categorical'; categories: string[]; example: string | null }
export type FeatureSpec = NumericFeature | CategoricalFeature;

export interface ClassifierSchema {
  slug: string;
  displayName: string;
  labels: string[];
  positiveLabel: string;
  threshold: number;
  features: FeatureSpec[];
  /** Audited, but NOT inputs of the model. */
  sensitiveAttributes: string[];
  modelCard: string;
  licence: string;
  versions: Record<string, string>;
  modelVersion: string;
  trainedAt: string;
}

export interface ClassifierPrediction {
  label: string;
  /** Probability of the positive label. */
  probability: number;
  probabilities: Record<string, number>;
  modelVersion: string;
  latencyMs: number;
}

/** A dataset an audit can use (GET {engine}/evals/datasets). */
export interface DatasetInfo {
  name: string;
  role: 'scoring' | 'current';
  rows: number;
  sha256: string;
  labelled: boolean;
  description: string;
  source: string;
  sensitiveAttributes: string[];
  columns: string[];
}

// ---- The audit report stored with a classifier run (runs.report)
/** A point estimate with its 95% bootstrap interval (the bounds are null when the interval could not be estimated). */
export interface Estimate { estimate: number; lower: number | null; upper: number | null }

export interface ReliabilityBin { lower: number; upper: number; count: number; meanPredicted: number | null; observedRate: number | null }

export interface FairnessGroup { group: string; rows: number; positives: number; assessed: boolean; selectionRate: number | null; tpr: number | null }
export interface FairnessAttribute { attribute: string; groups: FairnessGroup[]; ratio: Estimate | null; gap: Estimate | null }

export type DriftReading = 'stable' | 'moderate' | 'significant';
export interface DriftBin { label: string; reference: number; current: number }
export interface DriftFeature { feature: string; type: 'numeric' | 'categorical'; psi: number; reading: DriftReading; bins: DriftBin[] }

export interface Finding { checkId: string; status: 'pass' | 'fail' | 'not_applicable' | 'error'; text: string }

export interface WorstError { row: number; actual: 0 | 1; predicted: 0 | 1; probability: number; features: Record<string, string | number | null> }

export interface ReportDataset { name: string; rows: number; sha256: string }

export interface RunReport {
  model?: { note?: string; slug?: string; displayName?: string; modelVersion?: string; servedVersion?: string; trainedAt?: string; threshold?: number | null;
    versions?: Record<string, string>; trainingMetrics?: Record<string, number>; modelCard?: string; licence?: string; labels?: string[]; positiveLabel?: string };
  datasets: { scoring: ReportDataset; current: ReportDataset };
  settings: { positiveLabel: string; threshold: number | null; bootstrapResamples: number; seed: number; minGroupRows: number; minGroupPositives: number; sensitiveAttributes: string[]; features: string[] };
  notes?: string;
  /** Set when the model could not be scored: every check is then an ERROR and the parts below that need scores are missing. */
  error?: string;
  findings: Finding[];
  performance?: { auc: Estimate; f1: Estimate; accuracy: Estimate };
  confusionMatrix?: ConfusionMatrix;
  classMetrics?: ClassMetrics[];
  calibration?: { ece: Estimate; brier: number; bins: ReliabilityBin[] };
  fairness?: { declared: string[]; attributes: FairnessAttribute[]; worst: { ratio: string | null; gap: string | null } };
  drift?: { features: DriftFeature[]; maxPsi?: number; maxFeature?: string; error?: string };
  worstErrors?: WorstError[];
}
