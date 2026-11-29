import type { TestCase } from '@/types';
import { DatasetCaseEditor } from './DatasetCaseEditor';
import { ConversationalCaseEditor } from './ConversationalCaseEditor';
import { RagCaseEditor } from './RagCaseEditor';

interface Props { value: TestCase; onChange: (next: TestCase) => void; readOnly: boolean }

/** One variant per bot type, selected by the discriminant. TypeScript narrows `value` in each branch. */
export function TestCaseEditor({ value, onChange, readOnly }: Props) {
  switch (value.botType) {
    case 'rag': return <RagCaseEditor value={value} onChange={onChange} readOnly={readOnly} />;
    case 'conversational': return <ConversationalCaseEditor value={value} onChange={onChange} readOnly={readOnly} />;
    case 'classifier': return <DatasetCaseEditor value={value} onChange={onChange} readOnly={readOnly} />;
  }
}
