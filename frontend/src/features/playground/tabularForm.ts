import type { ClassifierSchema, FeatureSpec } from '@/types';

/** What the inputs hold: always strings (a select's value or the text of a number box). An empty string means "not given". */
export type FormValues = Record<string, string>;
export type FormErrors = Record<string, string>;

export const emptyValues = (schema: ClassifierSchema): FormValues => Object.fromEntries(schema.features.map((f) => [f.name, '']));

/** The example row the model's metadata carries for each feature. */
export const exampleValues = (schema: ClassifierSchema): FormValues =>
  Object.fromEntries(schema.features.map((f) => [f.name, f.example === null || f.example === undefined ? '' : String(f.example)]));

function check(f: FeatureSpec, raw: string): string | undefined {
  const text = raw.trim();
  if (text === '') return f.nullable ? undefined : 'Required.';
  if (f.type === 'categorical') return f.categories.includes(text) ? undefined : 'Choose one of the listed values.';
  const n = Number(text);
  if (!Number.isFinite(n)) return 'Enter a number.';
  if (f.integer && !Number.isInteger(n)) return 'Enter a whole number.';
  if (n < f.min || n > f.max) return `Must be between ${f.min} and ${f.max} (the range the model was trained on).`;
  return undefined;
}

/** One message per invalid field (the model's own 422 messages are shown by the panel if anything still slips through). */
export function validate(schema: ClassifierSchema, values: FormValues): FormErrors {
  const errors: FormErrors = {};
  for (const f of schema.features) {
    const message = check(f, values[f.name] ?? '');
    if (message) errors[f.name] = message;
  }
  return errors;
}

/** The request body: numbers as numbers, categories as text, an empty optional field as null. Call only after `validate` returned no errors. */
export function toFeatures(schema: ClassifierSchema, values: FormValues): Record<string, string | number | null> {
  return Object.fromEntries(schema.features.map((f) => {
    const text = (values[f.name] ?? '').trim();
    return [f.name, text === '' ? null : f.type === 'numeric' ? Number(text) : text];
  }));
}

/** Plain-language range hint shown under a numeric field. */
export const rangeHint = (f: FeatureSpec): string => (f.type === 'numeric' ? `${f.integer ? 'Whole number' : 'Number'}, ${f.min} to ${f.max}${f.nullable ? ', optional' : ''}` : f.nullable ? 'Optional' : '');
