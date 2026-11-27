export interface EditorProps<T> {
  value: T;
  onChange: (next: T) => void;
  /** Published test sets are locked: every editor renders read-only. */
  readOnly: boolean;
}
