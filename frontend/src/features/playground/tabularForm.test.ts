import { describe, expect, it } from 'vitest';
import type { ClassifierSchema } from '@/types';
import { emptyValues, exampleValues, rangeHint, toFeatures, validate } from './tabularForm';

const schema: ClassifierSchema = {
  slug: 'adult_logreg', displayName: 'Adult', labels: ['<=50K', '>50K'], positiveLabel: '>50K', threshold: 0.5, sensitiveAttributes: ['sex', 'race'],
  modelCard: 'card', licence: 'CC', versions: {}, modelVersion: 'adult_logreg@1', trainedAt: '2026-01-01',
  features: [
    { name: 'age', type: 'numeric', min: 17, max: 90, integer: true, nullable: false, example: 37 },
    { name: 'hours', type: 'numeric', min: 0, max: 99.5, integer: false, nullable: true, example: null },
    { name: 'workclass', type: 'categorical', categories: ['Private', 'State-gov'], nullable: true, example: 'Private' },
    { name: 'marital', type: 'categorical', categories: ['Divorced', 'Widowed'], nullable: false, example: 'Widowed' },
  ],
};
const ok = { age: '37', hours: '', workclass: '', marital: 'Widowed' };

describe('schema-driven form', () => {
  it('builds empty values and an example row from the schema', () => {
    expect(emptyValues(schema)).toEqual({ age: '', hours: '', workclass: '', marital: '' });
    expect(exampleValues(schema)).toEqual({ age: '37', hours: '', workclass: 'Private', marital: 'Widowed' });
  });

  it('accepts a valid row; optional fields may stay empty', () => {
    expect(validate(schema, ok)).toEqual({});
  });

  it('requires the required fields and says so', () => {
    expect(validate(schema, { ...ok, age: '', marital: '' })).toEqual({ age: 'Required.', marital: 'Required.' });
  });

  it('checks type, whole numbers and the trained range', () => {
    expect(validate(schema, { ...ok, age: 'abc' }).age).toBe('Enter a number.');
    expect(validate(schema, { ...ok, age: '37.5' }).age).toBe('Enter a whole number.');
    expect(validate(schema, { ...ok, age: '200' }).age).toContain('between 17 and 90');
    expect(validate(schema, { ...ok, age: '16' }).age).toContain('between 17 and 90');
    expect(validate(schema, { ...ok, hours: '40.5' })).toEqual({});
    expect(validate(schema, { ...ok, hours: 'Infinity' }).hours).toBe('Enter a number.');
  });

  it('only accepts listed categories', () => {
    expect(validate(schema, { ...ok, workclass: 'Pirate' }).workclass).toBe('Choose one of the listed values.');
    expect(validate(schema, { ...ok, marital: 'Divorced' })).toEqual({});
  });

  it('builds the request: numbers as numbers, empty optional fields as null', () => {
    expect(toFeatures(schema, { age: ' 37 ', hours: '40.5', workclass: '', marital: 'Widowed' })).toEqual({ age: 37, hours: 40.5, workclass: null, marital: 'Widowed' });
  });

  it('describes the range under a numeric field', () => {
    expect(rangeHint(schema.features[0])).toBe('Whole number, 17 to 90');
    expect(rangeHint(schema.features[1])).toBe('Number, 0 to 99.5, optional');
    expect(rangeHint(schema.features[2])).toBe('Optional');
    expect(rangeHint(schema.features[3])).toBe('');
  });
});
