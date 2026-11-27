import type { ClassifierTestCase } from '@/types';
import { CLASSIFIER_LABELS } from '@/config/classifierLabels';
import { Input, Textarea } from '@/components/ui/Field';
import { Select } from '@/components/ui/Select';
import type { EditorProps } from './types';

/** Classifier format: document text or file, and the expected label. */
export function ClassifierCaseEditor({ value, onChange, readOnly }: EditorProps<ClassifierTestCase>) {
  return (
    <div className="space-y-3">
      <Textarea label="Document text" rows={4} value={value.documentText} disabled={readOnly} onChange={(e) => onChange({ ...value, documentText: e.target.value })} />
      <Input label="File name (optional)" value={value.fileName ?? ''} disabled={readOnly} onChange={(e) => onChange({ ...value, fileName: e.target.value || undefined })} />
      <Select label="Expected label" value={value.expectedLabel} disabled={readOnly} onChange={(v) => onChange({ ...value, expectedLabel: v })} options={CLASSIFIER_LABELS.map((l) => ({ value: l, label: l }))} placeholder="Select a label" />
    </div>
  );
}
